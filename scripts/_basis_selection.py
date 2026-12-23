"""Compare schedules for choosing the next Gaussian basis. No reference answers here.

Use the first two inexpensive solves for a pilot. A fixed rule or a model selects
one new width range. All acceptance tests, tolerances and limits stay with the
original solvers. The pilot is charged, including when its range is discarded.
"""

import math
import time

import _experiment_choice as choice
import _three_body as three
import _two_body as two

TASK = """The observations are the first two Gaussian-basis results for a nonrelativistic bound-state
calculation in units with hbar=1. Each potential is inverse/r + linear*r + square*r^2.
For two particles mu is the reduced mass and level counts S-wave radial excitations starting at 0.
For three particles the state has L=0, the masses can include null (infinite mass), and distances
are between the numbered pairs. All reported lengths are rms. Select a width range for the remaining
calculation. Too high a minimum misses short distances. Too low a maximum misses the tail. Too
wide a range can leave the basis sparse. Keep reuses the pilot. Changing the range restarts growth.
The solver will independently test density, both ends of the range, and for three particles another
random seed. Aim to resolve all observables within the tolerances at low cost. The reference answers
are unavailable. The predicted change concerns the final value versus the second pilot, not the error."""
LABELS = {"keep": "현재 범위 유지", "shorter": "최소 폭 절반", "longer": "최대 폭 두 배",
          "balanced": "관측 거리 중심으로 재설정", "wide": "짧은 거리와 꼬리까지 확장"}


class _ThreeRuns(three._Runs):
    """Reuse the pilot when strict growth starts with its exact same nested basis."""

    def __call__(self, base, size, r_min, r_max, purpose, seed):
        if purpose == "grow" and size in self.ladder[:2]:
            for row in self.rows[:2]:
                if (row["extends"], row["requested"], row["r_min"], row["r_max"], row["seed"]) == (
                        base and base["index"], size, r_min, r_max, seed):
                    return row
        return super().__call__(base, size, r_min, r_max, purpose, seed)


def pilot(case):
    """Use the solver's normal start and seed. Reuse matching rows in the subsequent solve."""
    problem, lo, hi = case["problem"], case["r_min"], case["r_max"]
    if case["bodies"] == 2:
        cfg = {**two.DEFAULTS, **case["settings"]}
        run = two._Runs(problem, cfg)
        for size in (cfg["start"], cfg["start"] + cfg["step"]):
            run(lo, hi, size, "grow")
    else:
        cfg = {**three.DEFAULTS, **case["settings"]}
        run = _ThreeRuns(problem, cfg)
        base = None
        for size in run.ladder[:2]:
            base = run(base, size, lo, hi, "grow", cfg["seed"])
    return run


def _lengths(case, row):
    return [row[name] for name in case["tolerance"] if name != "energy"]


def options(case, row):
    """Proposals from measured length scales, not assumed physical answers."""
    lo, hi = case["r_min"], case["r_max"]
    lengths = _lengths(case, row)
    shortest, longest = min(lengths), max(lengths)
    bounds = {"keep": (lo, hi), "shorter": (lo / 2, hi), "longer": (lo, hi * 2),
              "balanced": (shortest / 8, longest * 2), "wide": (shortest / 32, longest * 4)}
    return {k: {"r_min": low, "r_max": high} for k, (low, high) in bounds.items() if 0 < low < high < math.inf}


def _rule(case, row):
    """A fixed, auditable alternative to asking a model, given the same pilot and choices."""
    lo, hi = case["r_min"], case["r_max"]
    lengths = _lengths(case, row)
    short, long = lo > min(lengths) / 4, hi < max(lengths) * 1.5
    if short and long:
        return "wide", "관측 거리보다 작은 쪽과 큰 쪽 모두 여유가 부족합니다."
    if short:
        return "shorter", "최소 폭이 가장 짧은 관측 거리의 1/4보다 큽니다."
    if long:
        return "longer", "최대 폭이 가장 긴 관측 거리의 1.5배에 못 미칩니다."
    if hi > 8 * max(lengths) or lo < min(lengths) / 64:
        return "balanced", "현재 범위가 관측 거리에 비해 넓어 기저가 성길 수 있습니다."
    return "keep", "양쪽 폭에 여유가 있어 예비 계산을 이어갑니다."


def _direction(delta, tolerance):
    return "within" if abs(delta) <= tolerance else "higher" if delta > 0 else "lower"


def _continue(case, run, bounds):
    lo, hi = bounds["r_min"], bounds["r_max"]
    if case["bodies"] == 2:
        quantities = two._guided(run, lo, hi, case["tolerance"], strict=True)
    else:
        quantities = three._strict(run, lo, hi, case["tolerance"])
    return {"quantities": quantities, "calculations": run.rows, "cost": run.cost()}


def trial(case, method, *, project=None, recorded=None):
    """Time only local work as solver CPU. A replay receives a saved choice, never an agent."""
    start, cpu = time.perf_counter_ns(), time.process_time_ns()
    wait, wait_cpu, metrics = 0, 0, {}
    if method == "baseline":
        solver = two if case["bodies"] == 2 else three
        judged = solver.judge(case["problem"], case["r_min"], case["r_max"], case["tolerance"], **case["settings"])
        result = {k: judged[k] for k in ("quantities", "calculations", "cost")}
    else:
        run = pilot(case)
        latest = run.rows[-1]
        choices = options(case, latest)
        if method == "rule":
            selected, reason = _rule(case, latest)
            answer = {"choice": selected, "reason": reason}
        elif method == "codex":
            if recorded is None:
                if project is None:
                    raise ValueError("Codex 선택에는 별도 사용 허용이 필요합니다.")
                observation = {**case, "pilot": [{k: r[k] for k in ("size", *case["tolerance"])} for r in run.rows]}
                before, used = time.perf_counter_ns(), time.process_time_ns()
                answer, metrics = choice.ask(TASK, observation, choices, case["tolerance"], project)
                wait, wait_cpu = time.perf_counter_ns() - before, time.process_time_ns() - used
            else:
                answer = choice.validate(recorded, choices, case["tolerance"])
        else:
            raise ValueError("지원하지 않는 선택 방법입니다.")
        result = _continue(case, run, choices[answer["choice"]])
        result.update(decision=answer, choices=choices)
        if method == "codex":
            name = answer["quantity"]
            delta = result["quantities"][name]["value"] - latest[name]
            result["observed"] = {"delta": delta, "direction": _direction(delta, case["tolerance"][name])}
    timing = {"cpu_ns": time.process_time_ns() - cpu - wait_cpu, "elapsed_ns": time.perf_counter_ns() - start,
              "wait_ns": wait, **metrics}
    return result, timing
