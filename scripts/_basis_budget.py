"""Prioritize one more strict calculation per unresolved input using measured training outcomes.

Inference is local. It sees the pilot, the first strict check and alternative bounds.
Labels, solver seeds and the evaluation budget never enter the regressor.
"""
import math
from statistics import median
import struct
import time

import _basis_policy as policy
import _basis_retry as retry
import _basis_selection as basis
import _refinement as refinement

FORMAT = "think-tank.retry-forest.v1"
ORDERS = ("input", "change", "rate")


def _names(bodies):
    return (basis.two if bodies == 2 else basis.three).QUANTITIES


def _features(case, pilot, first, choice):
    physical = policy.features(case, pilot)
    current = first["decision"]["choice"]
    for name in (current, choice):
        physical.extend(int(key == name) for key in policy.CHOICES)
    for name in _names(case["bodies"]):
        q = first["quantities"][name]
        tol = case["tolerance"][name]
        changes = q["evidence"]["changes"]
        physical.extend([int(q["verdict"] == "converged"), math.log1p(q["error_estimate"] / tol)])
        for k in ("density", "longer", "shorter", "seed"):
            physical.append(math.log1p(changes[k] / tol) if k in changes else -1.)
    return struct.unpack(f"{len(physical)}f", struct.pack(f"{len(physical)}f", *physical))


def train(initial, method, records, *, leaf, seed=538):
    """Fit a separate recovery probability per observable and one time for the entire retry."""
    from sklearn.ensemble import ExtraTreesRegressor

    bodies = initial["bodies"]
    policy.validate(initial, bodies)
    names = _names(bodies)
    features, targets = [], []
    for record in records:
        case, first = record["case"], record["first"]
        if (case["bodies"] != bodies or policy._regime(case) not in initial["regimes"]
                or not retry.held(first) or set(record["arms"]) != set(retry.alternatives(first))):
            raise ValueError("같은 체수에서 보류한 입력과 모든 대안의 채점이 필요합니다.")
        for choice in policy.CHOICES:
            if choice not in record["arms"]:
                continue
            arm = record["arms"][choice]
            seconds = arm["ns"] / 1e9
            solved = set(arm["resolved"])
            if not solved.issubset(retry.held(first)) or not 0 < seconds < math.inf:
                raise ValueError("새 정답 항목과 검산 시간을 확인하세요.")
            features.append(_features(case, record["pilot"], first, choice))
            targets.append([int(n in solved and not arm["bad"]) for n in names] + [seconds])
    if not targets:
        raise ValueError("추가 검산을 학습할 자료가 없습니다.")
    scale = median(y[-1] for y in targets)
    for y in targets:
        y[-1] /= scale
    reg = ExtraTreesRegressor(n_estimators=64, min_samples_leaf=leaf, max_depth=7, n_jobs=1,
                              random_state=seed).fit(features, targets)

    def tree(t, j):
        if t.children_left[j] < 0:
            row = t.value[j, :, 0].tolist()
            row[-1] *= scale
            return row
        return [int(t.feature[j]), float(t.threshold[j]), tree(t, t.children_left[j]), tree(t, t.children_right[j])]

    model = {"format": FORMAT, "initial": initial, "method": method, "examples": len(records), "min_rate": 0.,
             "trees": [tree(t.tree_, 0) for t in reg.estimators_]}
    validate(model, bodies)
    return model


def validate(model, bodies):
    """Only allow small, finite numeric trees. No deserialization of executable objects."""
    def number(x):
        return type(x) in (int, float) and math.isfinite(x)

    n = len(_names(bodies))
    columns = (15 if bodies == 2 else 28) + 2 * len(policy.CHOICES) + 6 * n

    def tree(t, depth):
        if type(t) is not list or depth > 10:
            return False
        if len(t) == n + 1:
            return (all(number(v) and 0 <= v <= 1 for v in t[:-1])
                    and number(t[-1]) and 1e-9 <= t[-1] <= 1e9)
        return (len(t) == 4 and type(t[0]) is int and 0 <= t[0] < columns and number(t[1])
                and tree(t[2], depth + 1) and tree(t[3], depth + 1))

    if (not isinstance(model, dict) or set(model) != {"format", "initial", "method", "examples", "min_rate", "trees"}
            or model["format"] != FORMAT or type(bodies) is not int or bodies not in (2, 3)
            or model["method"] not in ("fixed", "learned")
            or not number(model["min_rate"]) or model["min_rate"] < 0
            or type(model["examples"]) is not int or model["examples"] < 1
            or not isinstance(model["trees"], list) or not 1 <= len(model["trees"]) <= 256
            or not all(tree(t, 0) for t in model["trees"])):
        raise ValueError("추가 검산 모형의 후보·비용·숫자 트리를 확인하세요.")
    policy.validate(model["initial"], bodies)


def predict(case, pilot, first, model):
    """No retries are run here. Use one joint cost even when multiple quantities improve."""
    options = retry.alternatives(first)
    unresolved = retry.held(first)
    if not unresolved or not options:
        return None
    names = _names(case["bodies"])
    candidates = []
    for key in policy.CHOICES:
        if key not in options:
            continue
        x = _features(case, pilot, first, key)
        totals = [0.] * (len(names) + 1)
        for node in model["trees"]:
            while len(node) == 4:
                node = node[2] if x[node[0]] <= node[1] else node[3]
            for j, value in enumerate(node):
                totals[j] += value
        seconds = totals[-1] / len(model["trees"])
        probabilities = {n: totals[j] / len(model["trees"]) for j, n in enumerate(names) if n in unresolved}
        gain = sum(probabilities.values())
        candidates.append({"choice": key, "seconds": seconds, "probability": probabilities, "gain": gain,
                           "rate": gain / seconds})
    best = max(candidates, key=lambda x: x["rate"])
    trigger = refinement._diagnose(first["quantities"])
    return {**best, "change": trigger["ratio"] if trigger else 0., "eligible": best["rate"] > model["min_rate"]}


def begin(case, model):
    """One fully charged initial calculation plus the prediction used for queueing."""
    start = time.perf_counter_ns()
    measured, timing = policy.trial(case, model["initial"], model["method"])
    first = {**retry.evidence(measured), "decision": measured["decision"], "choices": measured["choices"]}
    offer = predict(case, measured["calculations"][:2], first, model)
    elapsed = time.perf_counter_ns() - start
    return {"first": first, "offer": offer, "initial_ns": timing["elapsed_ns"], "elapsed_ns": elapsed}


def order(rows, mode):
    """Stable tie-breaking follows input order. All modes see identical eligible candidates."""
    if mode not in ORDERS:
        raise ValueError("추가 검산 순서를 확인하세요.")
    queue = [i for i, row in enumerate(rows) if row["offer"] and row["offer"]["eligible"]]
    if mode != "input":
        queue.sort(key=lambda i: -rows[i]["offer"][mode])
    return queue
