"""Limited follow-ups for unresolved observables. Reference answers never enter this module."""

import time

import _basis_selection as basis
import _experiment_choice as choice

# A request costs time even when it picks the same trial as the local rule.
# Use only the immediately preceding local attempt, on this machine.
WAIT_NS = 8_000_000_000
TASK = """The two pilot rows are the final values of two independent strict Gaussian-basis
calculations of the same problem. The keys in changes are absolute changes when varying
basis size, either end of the width range or the random seed. For two particles level starts
at zero. Pair potentials are inverse/r + linear*r + square*r^2, in units with hbar=1.
A null mass is infinite. Distances are rms. Choose the last new starting width range.
Predict the change in one final observable from the second row. No reference values are available."""


def passed(quantities):
    return {k for k, q in quantities.items() if q["verdict"] == "converged"}


def _free_particle(case):
    """One particle has no attractive or confining interaction with either of the others."""
    if case["bodies"] == 2:
        return False
    pairs = case["problem"]["potentials"].values()
    return sum(p["inverse"] < 0 or p["linear"] > 0 or p["square"] > 0 for p in pairs) < 2


def _spread(case):
    """Heuristic ordering of the same two ranges. Never used to decide convergence."""
    problem = case["problem"]
    if case["bodies"] == 2:
        # The Gaussian basis can become nearly redundant around a single oscillator scale.
        return problem["square"] > 0 and not (problem["linear"] or problem["inverse"])
    pairs = problem["potentials"].values()
    # A short-distance cusp inside a trap can need a range wider than the observed distances.
    return all(any(p.values()) for p in pairs) and any(p["inverse"] for p in pairs) and any(p["square"] for p in pairs)


def _diagnose(quantities):
    """Choose the largest measured instability relative to the requested accuracy."""
    candidates = [(change / q["tolerance"], name, check)
                  for name, q in quantities.items() if q["verdict"] != "converged"
                  for check, change in q["evidence"]["changes"].items()]
    if not candidates:
        return None
    ratio, target, check = max(candidates)
    return {"quantity": target, "check": check, "ratio": ratio}


def _propose(case, trial, diagnosis, used):
    """Try the offending boundary when it improves energy, otherwise redistribute the widths."""
    quantities = trial["quantities"]
    values = {k: q["value"] for k, q in quantities.items()}
    opts = {k: v for k, v in basis.options(case, values).items()
            if (v["r_min"], v["r_max"]) not in used}
    check = diagnosis["check"]
    if check in ("shorter", "longer"):
        index = quantities[diagnosis["quantity"]]["evidence"]["compared"][check]
        if trial["calculations"][index - 1]["energy"] < values["energy"] and check in opts:
            return opts, check
    centered = ("wide", "balanced") if _spread(case) else ("balanced", "wide")
    for key in (*centered, "shorter", "longer"):
        if key in opts and key not in used.values():
            return opts, key
    return opts, next(iter(opts), None)


def _conflicts(earlier, later):
    """No two acceptable values may be farther apart than their combined tolerances."""
    disputed = set()
    for name in passed(earlier) & passed(later):
        a, b = earlier[name], later[name]
        if abs(a["value"] - b["value"]) > a["tolerance"] + b["tolerance"]:
            disputed.add(name)
    # A smaller variational upper bound can contradict even a previously stable energy.
    for a, b in ((earlier["energy"], later["energy"]), (later["energy"], earlier["energy"])):
        if (a["verdict"] == "converged"
                and b["value"] + b["evidence"]["roundoff"] < a["value"] - a["tolerance"]):
            disputed.add("energy")
    return disputed


def select(attempts):
    """Keep a single report, improving only on a strict superset of accepted observables."""
    chosen, disputed = 0, set()
    for i, trial in enumerate(attempts):
        values = trial["quantities"]
        for earlier in attempts[:i]:
            disputed.update(_conflicts(earlier["quantities"], values))
        if disputed:
            break
        if passed(values) > passed(attempts[chosen]["quantities"]):
            chosen = i
    return chosen, disputed


def _consult(project, case, attempts, choices, recorded):
    if recorded is not None:
        return choice.validate(recorded["decision"], choices, case["tolerance"]), recorded["wait_ns"], recorded["usage"]
    if project is None:
        raise ValueError("Codex 요청에는 연구 폴더와 별도 동의가 필요합니다.")
    rows = []
    for entry in attempts:
        row = {k: q["value"] for k, q in entry["quantities"].items()}
        changes = {k: q["evidence"]["changes"] for k, q in entry["quantities"].items()}
        rows.append({**entry["bounds"], **row, "changes": changes})
    start = time.perf_counter_ns()
    answer, usage = choice.ask(TASK, {**case, "pilot": rows}, choices, case["tolerance"], project)
    return answer, time.perf_counter_ns() - start, usage


def _compact(result):
    # The per-solve row numbers only make sense in the solver's internal trace.
    return {k: {**q, "evidence": {key: q["evidence"][key] for key in ("changes", "roundoff")}}
            for k, q in result["quantities"].items()}


def refine(case, *, rounds=2, allow_codex=False, project=None, replay=None, check_source=None):
    """Replay the original once, then at most two fresh strict runs. Never pool their best numbers."""
    if type(rounds) is not int or rounds not in (1, 2) or type(allow_codex) is not bool or (allow_codex and rounds != 2):
        raise ValueError("추가 계산은 1~2회입니다. Codex는 두 번째 추가 계산에서만 선택할 수 있습니다.")
    attempts, used = [], {}
    bounds = {k: case[k] for k in ("r_min", "r_max")}
    proposal, gate = None, "local" if not allow_codex else "unneeded"
    wait_ns, usage = 0, {}
    for index in range(rounds + 1):
        result, timing = basis.trial({**case, **bounds}, "baseline")
        if index == 0 and check_source:
            check_source(result)
        if replay is not None:
            timing = replay["attempts"][index]["timing"]
            if (set(timing) != {"elapsed_ns", "cpu_ns", "wait_ns"} or timing["wait_ns"] != 0
                    or any(type(v) is not int or v < 0 for v in timing.values())):
                raise ValueError("저장된 계산 시간을 확인하세요.")
        values = _compact(result)
        if proposal:
            name = proposal["trigger"]["quantity"]
            previous = attempts[-1]["quantities"]
            proposal["reduced"] = values[name]["error_estimate"] < previous[name]["error_estimate"]
            if "decision" in proposal:
                key = proposal["decision"]["quantity"]
                delta = values[key]["value"] - previous[key]["value"]
                proposal["observed"] = basis._direction(delta, values[key]["tolerance"])
        attempts.append({"bounds": bounds, "proposal": proposal, "cost": result["cost"],
                         "timing": timing, "quantities": values})
        chosen, disputed = select(attempts)
        used[(bounds["r_min"], bounds["r_max"])] = proposal["choice"] if proposal else "keep"
        if disputed:
            stop = "conflict"
            break
        if _free_particle(case):
            stop = "free_particle"
            break
        if len(passed(values)) == len(values):
            stop = "resolved"
            break
        if index == rounds:
            stop = "limit"
            break
        diagnosis = _diagnose(values)
        if diagnosis is None:
            stop = "missing"
            break
        options, key = _propose({**case, **bounds}, result, diagnosis, used)
        if key is None:
            stop = "exhausted"
            break
        proposal = {"trigger": diagnosis, "choice": key}
        if index == 1 and allow_codex:
            if timing["elapsed_ns"] < WAIT_NS:
                gate = "fast"
            elif len(options) < 2:
                gate = "single"
            else:
                gate = "asked"
                recorded = None
                if replay is not None:
                    recorded = {"decision": replay["attempts"][2]["proposal"]["decision"],
                                "wait_ns": replay["wait_ns"], "usage": replay["usage"]}
                answer, wait_ns, usage = _consult(project, case, attempts, options, recorded)
                proposal.update(decision=answer, choice=answer["choice"])
        bounds = options[proposal["choice"]]
    return {"rounds": rounds, "allow_codex": allow_codex, "attempts": attempts, "selected": chosen,
            "stop": stop, "disputed": sorted(disputed), "gate": gate, "wait_ns": wait_ns, "usage": usage}
