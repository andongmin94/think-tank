"""Compare a replayed three-body result with its lowest open dissociation threshold.

This is a separate, read-only diagnostic. No pair energy enters the solver,
its convergence tests or its selection of a Gaussian width. Units have hbar=1.
"""
import argparse
import json
import math
from pathlib import Path
import sys

PAIRS = ("12", "13", "23")

# Fixed nucleus, atomic units. Columns are ion, energy, <r_eN²>, <r_ee²>.
# Frolov arXiv:1509.05940 tables I and III; Drake, High Precision Calculations
# for Helium, table 11.6. For H- also see Frolov arXiv:1505.07859 table III.
# Only this post-check sees the published numbers. Keep older benchmarks frozen.
IONS = {
    1: ("H⁻", -0.5277510165443772, 11.913699678051262, 25.2020252912),
    2: ("He", -2.9037243770341196, 1.1934829950189353, 2.516439312833),
    3: ("Li⁺", -7.279913412669306, 0.44627901120132874, 0.927064803063),
    4: ("Be²⁺", -13.655566238423587, 0.23206731553080959, 0.477946525143),
}


def _finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("유한한 수가 필요합니다.")
    return value


def channels(problem):
    """When k separates from ij, both cross potentials must tend to zero."""
    masses, potentials = problem["masses"], problem["potentials"]
    if (not isinstance(masses, list) or len(masses) != 3 or masses.count(None) > 1
            or any(m is not None and _finite(m) <= 0 for m in masses) or set(potentials) != set(PAIRS)):
        raise ValueError("질량 세 개와 12, 13, 23 쌍의 퍼텐셜을 확인하세요.")
    confined = set()
    for pair, p in potentials.items():
        if (set(p) != {"inverse", "linear", "square"} or _finite(p["linear"]) < 0
                or _finite(p["square"]) < 0):
            raise ValueError("선형·제곱 항은 0 이상이어야 합니다.")
        _finite(p["inverse"])
        if p["linear"] or p["square"]:
            confined.add(pair)
    for pair in PAIRS:
        p = potentials[pair]
        energy = None
        if confined - {pair}:
            kind = "closed"
        elif p["linear"] or (p["square"] and p["inverse"]):
            kind = "unsolved"
        elif not p["square"] and p["inverse"] >= 0:
            # No bound pair. Complete breakup at zero is possible here.
            kind = "free"
            energy = 0.
        else:
            a, b = (masses[int(k) - 1] for k in pair)
            inverse_mu = math.fsum(1 / m for m in (a, b) if m is not None)
            if p["square"]:
                kind = "harmonic"
                energy = 1.5 * math.sqrt(2 * p["square"] * inverse_mu)
            else:
                kind = "coulomb"
                energy = -p["inverse"] ** 2 / (2 * inverse_mu)
            if not _finite(energy):
                raise ValueError("문턱 계산의 수치 범위를 벗어났습니다. 단위를 조정하세요.")
        yield {"pair": pair, "kind": kind, "energy": energy}


def literature(problem, units, samples):
    """Only match the exact Hamiltonian. A finite mass or a trap changes the reference."""
    if not units or units["energy"] not in ("Eh", "Ha") or units["distance"] not in ("a0", "a₀"):
        return None
    masses, potentials = problem["masses"], problem["potentials"]
    if masses.count(1) != 2 or masses.count(None) != 1 or any(p["linear"] or p["square"] for p in potentials.values()):
        return None
    nucleus = str(masses.index(None) + 1)
    electrons, = [k for k in PAIRS if nucleus not in k]
    charges = {-p["inverse"] for k, p in potentials.items() if nucleus in k}
    if potentials[electrons]["inverse"] != 1 or len(charges) != 1:
        return None
    charge = charges.pop()
    if charge not in IONS:
        return None
    name, energy, en, ee = IONS[charge]
    references = {"energy": energy, **{"rms_r"+k: math.sqrt(ee if k == electrons else en) for k in PAIRS}}
    checks = {}
    for key, ref in references.items():
        value, tolerance = samples[key]
        if _finite(tolerance) <= 0:
            raise ValueError("문헌 대조에 양의 허용치가 필요합니다.")
        delta = abs(_finite(value) - ref)
        # Do not resolve a tolerance boundary more finely than the source table.
        guard = 1e-13 if key == "energy" else 1e-10
        within = None if abs(tolerance - delta) <= guard else delta <= tolerance
        checks[key] = {"reference": ref, "absolute_difference": delta, "within": within}
    return {"ion": name, "checks": checks,
            "sources": ["https://arxiv.org/pdf/1509.05940#page=15",
                        "https://users.physics.ox.ac.uk/~palmerc/FQMfiles/DrakeHeliumReview.pdf#page=6"]}


def compare(problem, energy, roundoff, converged, units=None, samples=None):
    """A trial value above the threshold never proves absence of binding."""
    _finite(energy)
    if type(converged) is not bool or (roundoff is not None and _finite(roundoff) < 0):
        raise ValueError("수렴 여부와 반올림 추정을 확인하세요.")
    rows = list(channels(problem))
    levels = [row["energy"] for row in rows if row["energy"] is not None]
    limit = gap = None
    upper = None if roundoff is None else _finite(energy + roundoff)
    if any(row["kind"] == "unsolved" for row in rows):
        status = "unsolved"
    elif not levels:
        status = "confined"
    else:
        limit = min(levels)
        status = "unresolved"
        if upper is not None:
            # Rayleigh–Ritz is one-sided. A useful upper bound can survive
            # a failed precision test. Never upgrade the convergence verdict.
            gap = _finite(limit - upper)
            # Do not treat last-place differences as a resolved separation.
            guard = 8 * max(map(math.ulp, (energy, roundoff, upper, limit)))
            status = "inconclusive"
            if gap > guard:
                status = "below" if converged else "upper_only"
            if gap > guard and any(
                row["energy"] == limit and all(p["inverse"] >= 0 for k, p in problem["potentials"].items()
                                                if k != row["pair"]) for row in rows
            ):
                # Relative kinetic energy and both remaining interactions are nonnegative.
                raise ValueError("입자 하나에 인력이 없는데 에너지가 해리 문턱보다 낮습니다. 계산을 확인하세요.")
    if samples is not None and samples["energy"][0] != energy:
        raise ValueError("문헌과 대조할 에너지가 문턱 대조에 사용한 값과 다릅니다.")
    return {"channels": rows, "threshold": limit, "energy": energy, "upper": upper, "gap": gap, "status": status,
            "literature": literature(problem, units, samples) if samples else None}


def study(project, refined=False):
    """Replay the selected record. The GUI replays first and sends numeric inputs and units."""
    import autoresearch
    from _publication_files import ensure_unlinked
    import three_body_convergence as three

    root, file = project / "research.json", project / three.STATE
    for path in (root, file):
        ensure_unlinked(path)
    with root.open("rb") as guard:
        autoresearch.lock_project(guard)
        raw = file.read_bytes()
        data = json.loads(raw)
        if refined:
            import refinement
            report = refinement.study(project, 3, verify=True)
            values = report["attempts"][report["selected"]]["quantities"]
            q = values["energy"]
            noise = q["evidence"]["roundoff"]
            if "energy" in report["disputed"] or noise > q["tolerance"]:
                noise = None
            accepted = q["verdict"] == "converged"
        else:
            try:
                three.verify(project)
            except three.Unconfirmed as exc:
                raise ValueError(str(exc)) from exc
            values = {item["id"]: item for item in data["quantities"]}
            q = values["energy"]
            noise = q["error"]["upper"]["value"] if q["error"] else None
            accepted = q["verdict"] == "converged"
        if file.read_bytes() != raw:
            raise ValueError("수렴 결과가 대조 중 변경됐습니다.")
        samples = {name: [v["value"], v["tolerance"]] for name, v in values.items()}
        return compare(data["input"]["problem"], q["value"], noise, accepted, data["input"]["units"], samples)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project", type=Path, nargs="?")
    parser.add_argument("--refined", action="store_true", help="Replay the adopted follow-up instead of the baseline")
    parser.add_argument("--values", help="Calculate from JSON values only, without loading or verifying a study")
    args = parser.parse_args(argv)
    if (args.project is None) == (args.values is None) or (args.refined and not args.project):
        parser.error("연구 폴더 또는 --values 중 하나를 선택하세요.")
    try:
        result = compare(**json.loads(args.values)) if args.project is None else study(args.project, args.refined)
        print(json.dumps(result, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
