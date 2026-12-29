"""A single additional strict basis check, with no access to reference answers."""
import time

import _basis_selection as basis
import _refinement as refinement


def held(result):
    return [name for name, value in result["quantities"].items() if value["verdict"] != "converged"]


def alternatives(first):
    chosen = first["decision"]["choice"]
    return [key for key, bounds in first["choices"].items() if bounds != first["choices"][chosen]]


def evidence(result):
    """Keep only measurements used by the selector and the conflict check."""
    return {"quantities": refinement._compact(result), "cost": result["cost"]}


def check(case, first, choice):
    """Use the original tolerances and basis limit. Reserve two fresh seeds for a 3-body retry."""
    if not held(first) or choice not in alternatives(first):
        raise ValueError("보류 항목과 이전과 다른 폭이 필요합니다.")
    conditions = {**case, **first["choices"][choice]}
    if case["bodies"] == 3:
        conditions["settings"] = {**case["settings"], "seed": case["settings"].get("seed", 1) + 2}
    result, timing = basis.trial(conditions, "baseline")
    return {"choice": choice, "bounds": first["choices"][choice], "seed": conditions["settings"].get("seed"),
            **evidence(result)}, timing


def select(first, retry):
    """Use a coherent superset of accepted quantities. Disputes always revoke acceptance."""
    selected, conflicts = refinement.select([first, retry])
    quantities = dict((first, retry)[selected]["quantities"])
    for name in conflicts:
        quantities[name] = {**quantities[name], "verdict": "inconclusive", "interval": None,
                            "reason": {"code": "conflict", "message": "두 검산이 충돌해 채택을 보류합니다."}}
    return {"quantities": quantities, "selected": selected, "conflicts": sorted(conflicts)}


def timed_check(case, first, choice):
    start = time.perf_counter_ns()
    retry, timing = check(case, first, choice)
    final = select(first, retry)
    return retry, final, {**timing, "elapsed_ns": time.perf_counter_ns() - start}
