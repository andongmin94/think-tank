"""Local, data-only predictor for allocating Gaussian basis calculations.

The solver owns the stopping rule and tolerances. Training uses measured, independently
graded candidate runs. Prediction sees the physical inputs and the two pilot rows only.
A fitted forest is a numeric JSON tree, never a pickle or an executable model.
"""

from collections import Counter
import math
from statistics import fmean, median
import struct
import time

import _basis_selection as basis

CHOICES = tuple(basis.LABELS)
MODEL = "think-tank.width-forest.v1"
MAX_BYTES = 8 * 1024 * 1024


def features(case, pilot):
    """Fixed coordinates for both models. No seed, timing, reference, label or final decision."""
    p = case["problem"]
    first, last = pilot
    if case["bodies"] == 2:
        keys = basis.two.QUANTITIES
        physical = [p[name] for name in ("mu", "level", "inverse", "linear", "square")]
    else:
        keys = basis.three.QUANTITIES
        physical = [1 / mass if mass else 0. for mass in p["masses"]]
        physical += [p["potentials"][pair][term] for pair in basis.three.PAIR_NAMES for term in basis.three.TERMS]
    lengths = [last[k] for k in keys[1:]]
    low, high = min(lengths), max(lengths)
    x = physical + [case["settings"]["max_basis"], math.log(case["r_min"] / low),
                    math.log(case["r_max"] / high), math.log(high / low)]
    for key in keys:
        tolerance = case["tolerance"][key]
        x.extend((last[key], math.asinh((last[key] - first[key]) / tolerance), math.log(tolerance)))
    # Match the float32 comparisons used by sklearn at fitting time.
    return list(struct.unpack(f"{len(x)}f", struct.pack(f"{len(x)}f", *x)))


def _regime(case):
    p = case["problem"]
    if case["bodies"] == 2:
        terms = [p[k] for k in ("inverse", "linear", "square")]
        return [case["settings"]["max_basis"], p["level"], *[int(v != 0) for v in terms]]
    terms = [p["potentials"][k][t] for k in basis.three.PAIR_NAMES for t in basis.three.TERMS]
    return [case["settings"]["max_basis"], *[int(m is None) for m in p["masses"]], *[int(v != 0) for v in terms]]


def train(examples, *, cost_weight, leaf, depth=6, trees=64, seed=619):
    """Each example gives the same five alternatives on one input, with elapsed ns and grade counts."""
    from sklearn.ensemble import ExtraTreesRegressor

    if not examples or not 0 <= cost_weight <= 2:
        raise ValueError("학습 사례와 계산 시간 가중치를 확인하세요.")
    bodies = examples[0]["case"]["bodies"]
    count = {2: 2, 3: 4}[bodies]
    x, y, regimes = [], [], []
    for row in examples:
        case, arms = row["case"], row["arms"]
        if case["bodies"] != bodies or set(arms) != set(CHOICES):
            raise ValueError("같은 체수의 다섯 후보를 모두 평가한 자료가 필요합니다.")
        limits = _regime(case)
        if limits not in regimes:
            regimes.append(limits)
        x.append(features(case, row["pilot"]))
        typical = median(a["ns"] for a in arms.values())
        scores = []
        for name in CHOICES:
            arm = arms[name]
            s = Counter(arm["score"])
            wrong = s["false"] + s["uncertain"]
            if (not (arm["ns"] > 0 and 0 <= s["correct"] <= count and 0 <= wrong <= count - s["correct"])):
                raise ValueError("계산 시간 또는 채점이 잘못됐습니다.")
            scores.append(s["correct"] / count - 2 * wrong - cost_weight * math.log2(1 + arm["ns"] / typical))
        center = fmean(scores)
        y.append([v - center for v in scores])
    estimator = ExtraTreesRegressor(n_estimators=trees, max_depth=depth, min_samples_leaf=leaf,
                                    random_state=seed, n_jobs=1).fit(x, y)

    def encode(t, j):
        if t.children_left[j] < 0:
            return t.value[j, :, 0].tolist()
        return [int(t.feature[j]), float(t.threshold[j]), encode(t, t.children_left[j]), encode(t, t.children_right[j])]

    average = list(map(fmean, zip(*y, strict=True)))
    policy = {"format": MODEL, "bodies": bodies, "choices": list(CHOICES), "regimes": regimes, "examples": len(x),
              "fixed": CHOICES[average.index(max(average))], "cost_weight": cost_weight,
              "trees": [encode(e.tree_, 0) for e in estimator.estimators_]}
    validate(policy, bodies)
    return policy


def validate(model, bodies):
    def numeric(v):
        return type(v) in (int, float) and math.isfinite(v)

    def node(t, depth):
        if not isinstance(t, list) or depth > 10:
            return False
        if len(t) == len(CHOICES):
            return all(numeric(v) and abs(v) < 100 for v in t)
        return (len(t) == 4 and type(t[0]) is int and 0 <= t[0] < (15 if bodies == 2 else 28)
                and numeric(t[1]) and node(t[2], depth+1) and node(t[3], depth+1))

    if (not isinstance(model, dict) or set(model) != {"format", "bodies", "choices", "regimes", "examples",
                                                     "fixed", "cost_weight", "trees"}
            or model["format"] != MODEL or model["bodies"] != bodies or model["choices"] != list(CHOICES)
            or model["fixed"] not in CHOICES or type(model["examples"]) is not int or model["examples"] <= 0
            or not numeric(model["cost_weight"]) or not 0 <= model["cost_weight"] <= 2
            or not isinstance(model["regimes"], list) or not model["regimes"]
            or not all(isinstance(r, list) and len(r) == (5 if bodies == 2 else 13)
                       and all(type(v) is int for v in r) for r in model["regimes"])
            or not isinstance(model["trees"], list) or not 1 <= len(model["trees"]) <= 256
            or not all(node(t, 0) for t in model["trees"])):
        raise ValueError("체수, 후보 목록과 숫자 트리로 구성된 폭 선택 모형을 확인하세요.")


def rank(case, pilot, model):
    """The top score is a relative utility, not an uncertainty or probability of convergence."""
    if case["bodies"] != model["bodies"] or _regime(case) not in model["regimes"]:
        raise ValueError("학습에 없는 기저 상한·준위·질량 유형 또는 퍼텐셜 구성입니다.")
    x = features(case, pilot)
    scores = [0.] * len(CHOICES)
    for tree in model["trees"]:
        while len(tree) == 4:
            tree = tree[2] if x[tree[0]] <= tree[1] else tree[3]
        for i, value in enumerate(tree):
            scores[i] += value
    return {k: s / len(model["trees"]) for k, s in zip(CHOICES, scores, strict=True)}


def trial(case, model, method):
    """Run exactly one policy. Do not run rejected alternatives or consult any reference."""
    start, cpu = time.perf_counter_ns(), time.process_time_ns()
    run = basis.pilot(case)
    options = basis.options(case, run.rows[1])
    if tuple(options) != CHOICES:
        raise ValueError("기저 폭 후보 다섯 가지를 모두 계산할 수 없습니다.")
    tic = time.perf_counter_ns()
    if method == "learned":
        scores = rank(case, run.rows, model)
        chosen, second = sorted(scores, key=scores.get, reverse=True)[:2]
        gap = scores[chosen] - scores[second]
        reason = f"예비 계산으로 예측한 1·2위 점수 차이 {gap:.4g}. 수렴 여부는 별도 수치 검사로 판정합니다."
        decision = {"choice": chosen, "scores": scores, "reason": reason}
    elif method == "fixed":
        chosen = model["fixed"]
        decision = {"choice": chosen, "reason": "학습 자료에서 평균 점수가 가장 높았던 폭 선택을 모든 입력에 적용합니다."}
    else:
        raise ValueError("학습 선택 또는 단일 전략을 지정하세요.")
    selection_ns = time.perf_counter_ns() - tic
    result = basis._continue(case, run, options[chosen])
    timing = {"cpu_ns": time.process_time_ns() - cpu, "elapsed_ns": time.perf_counter_ns() - start,
              "wait_ns": 0, "selection_ns": selection_ns}
    result.update(decision=decision, choices=options)
    return result, timing


def probe(case, model, *, project=None, replay=None):
    """An opt-in diagnostic only. The model may predict the least stable pilot observable and no other."""
    start, cpu = time.perf_counter_ns(), time.process_time_ns()
    run = basis.pilot(case)
    first, second = run.rows
    options = basis.options(case, second)
    scores = rank(case, run.rows, model)
    best, runner = sorted(scores, key=scores.get, reverse=True)[:2]
    tol = case["tolerance"]
    name = max(tol, key=lambda k: abs(second[k] - first[k]) / tol[k])
    if scores[best] - scores[runner] >= .05 or abs(second[name] - first[name]) <= tol[name]:
        return None
    target = {name: tol[name]}
    if replay is None:
        if project is None:
            raise ValueError("이 실험에는 Codex 한 번 사용 허용이 필요합니다.")
        rows = [{k: r[k] for k in ("size", *tol)} for r in run.rows]
        task = basis.TASK + (" Predict only the observable in 'target'. It has the largest absolute "
                             "pilot change relative to tolerance. Select for the whole calculation.")
        before, used = time.perf_counter_ns(), time.process_time_ns()
        answer, metrics = basis.choice.ask(task, {**case, "pilot": rows, "target": name}, options, target, project)
        wait, wait_cpu = time.perf_counter_ns() - before, time.process_time_ns() - used
    else:
        answer = basis.choice.validate(replay, options, target)
        wait, wait_cpu, metrics = 0, 0, {}
    result = basis._continue(case, run, options[answer["choice"]])
    delta = result["quantities"][name]["value"] - second[name]
    result.update(decision=answer, choices=options,
                  observed={"delta": delta, "direction": basis._direction(delta, tol[name])})
    timing = {"cpu_ns": time.process_time_ns() - cpu - wait_cpu,
              "elapsed_ns": time.perf_counter_ns() - start, "wait_ns": wait, **metrics}
    return result, timing
