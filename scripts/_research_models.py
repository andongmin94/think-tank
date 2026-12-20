"""Deterministic local experiments for autoresearch. Each call observes one condition."""

from itertools import pairwise
import math


def mixing_plan(atol: float) -> dict:
    return {
        "hypothesis": "유한한 적분 상한 R이 혼합각을 편향시켜 격자만 세분하면 목표 오차가 남는다.",
        "alternative": "R=4에서 격자만 세분해도 목표 오차 안에 들어간다.",
        "plan": "두 준위 합성 모형에서 V=0.1∫₀ᴿ x² exp(−x) dx, θ=½ arctan(V)를 도 단위로 계산한다. "
                "R=4에서 단위 길이당 분할 수 n을 8에서 16으로 늘려 격자 효과를 분리한다. "
                "유한 구간 해석식 V=0.1[2−(R²+2R+2)exp(−R)]과 무한 구간 V=0.2를 기준으로 "
                "격자 오차와 상한 편향 중 큰 쪽을 줄이도록 n 또는 R만 두 배로 바꾼다.",
        "stop_when": f"같은 R에서 연속 두 격자의 오차 성분 절댓값 합과 두 계산값의 차이가 각각 {atol:g}° "
                     "이하면 종료한다. R≤64, n≤4096 및 부동소수점 정밀도 한계를 지킨다.",
        "limitations": "결합 세기를 가정한 두 준위 합성 모형에만 해당한다. 실제 입자 측정이나 논문 재현 결과로 "
                       "해석할 수 없다. 두 해석식도 배정밀도로 평가한다.",
        "parameters": {"initial_cutoff": 4, "initial_density": 8, "max_cutoff": 64, "max_density": 4096},
    }


def mixing_step(parameters: dict, steps: list[dict], atol: float) -> dict:
    from mixing_angle import estimate

    prev = steps[-1] if steps else None
    r = prev["next_cutoff"] if prev else parameters["initial_cutoff"]
    n = prev["next_density"] if prev else parameters["initial_density"]
    if not (type(r) is int and type(n) is int and 4 <= r <= 64 and 8 <= n <= 4096):
        raise ValueError("저장된 혼합각 계산 조건이 범위를 벗어났습니다.")
    theta = estimate(r, n)
    finite = math.degrees(math.atan(0.1 * (2 - (r*r + 2*r + 2) * math.exp(-r)))) / 2
    reference = math.degrees(math.atan(0.2)) / 2
    grid, tail, total = abs(theta - finite), abs(finite - reference), abs(theta - reference)
    bound = grid + tail
    delta = abs(theta - prev["points"][0]["value"]) if prev else None
    step = {
        "index": len(steps) + 1, "action": f"R={r}, n={n}에서 중점법으로 혼합각 계산",
        "points": [{"size": n, "value": theta}], "cutoff": r, "density": n, "evaluations": r*n,
        "finite_reference": finite, "reference": reference, "grid_error": grid, "cutoff_bias": tail,
        "absolute_error": total, "error_sum": bound, "change": delta,
        "observation": f"θ={theta:.12g}°, 유한 구간 기준 {finite:.12g}°, 무한 구간 기준 {reference:.12g}°. "
                       f"격자 오차 {grid:.6g}°, 상한 편향 {tail:.6g}°, 전체 절대오차 {total:.6g}°."
                       + (f" 직전 조건과의 차이 {delta:.6g}°." if prev else ""),
    }
    status, conclusion = "running", ""
    next_r, next_n = r, n
    if atol < 8 * math.ulp(reference):
        status = "inconclusive"
        reason = f"허용치가 기준각에서 배정밀도 간격의 8배({8 * math.ulp(reference):.6g}°)보다 작다."
    elif prev and prev["cutoff"] == r and max(bound, prev["error_sum"], delta) <= atol:
        status = "completed"
        reason = f"같은 R에서 두 오차 합 {prev['error_sum']:.6g}°, {bound:.6g}°와 변화량이 모두 기준 이하다."
        initial = steps[0]["cutoff_bias"]
        contrast = ("초기 상한의 편향만으로도 허용치를 넘어 상한 확대가 필요했다." if initial > atol else
                    "초기 상한의 편향은 허용치 이하였다.")
        conclusion = (f"R=4의 상한 편향은 {initial:.6g}°였다. {contrast} "
                      f"R={r}, n={n}에서 θ={theta:.12g}°, 무한 구간 대비 절대오차 {total:.6g}°로 "
                      f"목표 {atol:g}°를 재확인했다.")
    elif not prev or bound <= atol:
        reason = ("상한을 고정한 대조 계산이 필요하다." if not prev else
                  "오차 합이 허용치 이하다. 더 촘촘한 격자로 독립적인 분할 결과를 확인한다.")
        next_n *= 2
    elif tail > grid:
        reason = "상한 편향이 격자 오차보다 크다. 격자 간격을 고정해 상한 효과를 분리한다."
        next_r *= 2
    else:
        reason = "격자 오차가 상한 편향 이상이다. 상한을 고정해 격자 오차를 줄인다."
        next_n *= 2
    if next_r > parameters["max_cutoff"] or next_n > parameters["max_density"]:
        status = "inconclusive"
        reason += " 필요한 다음 조건이 계산 한도를 넘는다."
    if status == "running":
        step.update(next_cutoff=next_r, next_density=next_n)
        follow = f"R={next_r}, n={next_n}에서 {next_r * next_n}개 중점을 평가한다."
    elif status == "completed":
        follow = "목표를 두 격자에서 확인해 계산을 종료한다."
    else:
        conclusion = f"{reason} 이 계산 범위에서는 목표 {atol:g}°의 달성 여부를 판단할 수 없다."
        follow = "판정을 유보한다. 더 높은 정밀도 또는 계산 한도가 필요하다."
    step.update(reason=reason, next_step=follow)
    return {"step": step, "status": status, "conclusion": conclusion}


def csv_plan(points: list[dict], atol: float) -> dict:
    return {
        "hypothesis": "크기 n에 따른 변화는 유한한 극한 L에 접근하는 L+a/n 또는 L+a/n² 형태로 예측된다.",
        "alternative": "값이 일정하거나 n에 선형으로 의존한다. 학습 구간의 방향이 바뀌면 교대 오차도 비교한다.",
        "plan": "크기순으로 마지막 두 점을 유보한다. 나머지 점에 최소제곱으로 모형들을 적합해 두 예측을 "
                "먼저 고정한다. 첫 유보점에서 모두 빗나가면 이 점까지 포함한 최근 구간만으로 다시 적합해 "
                "마지막 점에서 구간 의존성을 진단한다. 기존 예측의 실패는 유지한다.",
        "stop_when": f"두 유보점의 절대 예측오차가 모두 {atol:g} 이하인 원래 모형이 하나일 때만 선택한다. "
                     "4개 미만의 점, 모형 간 동률, 검증 실패는 판단을 유보한다.",
        "limitations": "공급된 표의 두 유보점에 대한 예측력만 비교한다. 참오차, 수렴 증명, 원자료의 "
                       "측정 조건과 인과관계는 확인하지 못한다. 새 관측값을 생성하지 않는다.",
        "parameters": {"points": points},
    }


def _predictions(train: list[dict], targets: list[dict]) -> dict:
    """Fit on train only. Scaling keeps the regressors bounded for inverse powers."""
    sizes = [p["size"] for p in train + targets]
    values = [p["value"] for p in train]
    count = len(values)
    inv = [sizes[0] / size for size in sizes]
    features = {"L+a/n": inv, "L+a/n²": [x*x for x in inv], "상수": None,
                "선형 추세": [(x-sizes[0]) / (sizes[count-1]-sizes[0]) for x in sizes]}
    changes = [b-a for a, b in pairwise(values)]
    if min(changes) < 0 < max(changes):
        features["교대 L+(-1)ⁱa/n"] = [v if i % 2 == 0 else -v for i, v in enumerate(inv)]
    scale = max(map(abs, values)) or 1
    y = [v/scale for v in values]
    mean = math.fsum(y) / count
    predictions = {}
    for name, xs in features.items():
        if xs is None:
            fitted = [mean * scale] * len(targets)
        else:
            center = math.fsum(xs[:count]) / count
            dx = [x-center for x in xs[:count]]
            denominator = math.fsum(x*x for x in dx)
            if not denominator:
                raise ArithmeticError("크기를 현재 정밀도로 구별할 수 없다.")
            slope = math.fsum(x*(v-mean) for x, v in zip(dx, y, strict=True)) / denominator
            fitted = [(mean + slope*(x-center))*scale for x in xs[count:]]
        if not all(map(math.isfinite, fitted)):
            raise ArithmeticError("예측값의 표현 범위를 넘었다.")
        predictions[name] = fitted
    return predictions


def csv_step(parameters: dict, steps: list[dict], atol: float) -> dict:
    points = parameters["points"]
    index = len(steps) + 1
    step = {"index": index}

    def outcome(status, reason, follow, conclusion=""):
        step.update(reason=reason, next_step=follow)
        return {"step": step, "status": status, "conclusion": conclusion}

    if len(points) < 4:
        step.update(action="유보 검증에 필요한 관측 수 확인", points=points,
                    observation=f"서로 다른 크기가 {len(points)}개다.")
        return outcome("inconclusive", "두 점 이상으로 적합하고 두 점으로 검증할 수 없다.",
                       f"새 크기에서 최소 {4-len(points)}개를 더 측정해야 한다.",
                       "자료가 부족해 경쟁 모형의 예측력을 구분할 수 없다.")

    if index == 1 or steps[-1].get("refit"):
        train, targets = (points[:-2], points[-2:]) if index == 1 else (points[-3:-1], points[-1:])
        label = "초기" if index == 1 else "최근 두 점"
        step.update(action=f"{label} 구간에서 모형 적합 후 유보점 예측 고정", points=train,
                    train_count=len(train), target_sizes=[p["size"] for p in targets])
        try:
            predictions = _predictions(train, targets)
        except ArithmeticError as exc:
            step.update(observation=f"{len(train)}개 점에서 적합 실패.")
            return outcome("inconclusive", str(exc), "크기 간격과 단위를 확인한다.", str(exc))
        summary = ", ".join(f"{name} " + " / ".join(f"{v:.10g}" for v in pred)
                            for name, pred in predictions.items())
        step.update(predictions=predictions, fits=len(predictions),
                    observation=f"{len(train)}개 점 사용. n={step['target_sizes']} 예측값은 {summary}.")
        reason = ("두 유보점의 관측값을 적합에 쓰지 않고 외삽 성능을 비교한다." if index == 1 else
                  "첫 예측이 모두 실패했다. 최근 구간에 한정하면 개선되는지 마지막 미사용 점에서 비교한다.")
        return outcome("running", reason, f"n={targets[0]['size']}의 실제 값과 대조한다.")

    first = index == 2
    actual = points[-2 if first else -1]
    predictions = steps[0]["predictions"]
    errors = {name: abs(v[0 if first else 1] - actual["value"]) for name, v in predictions.items()}
    if index == 4:
        errors.update({f"최근 구간 {name}": abs(v[0] - actual["value"]) for name, v in steps[-1]["predictions"].items()})
    step.update(action=f"유보점 n={actual['size']}에서 절대 예측오차 비교", points=[actual],
                observation=f"관측값 {actual['value']:.12g}. " + ", ".join(f"{k} {v:.6g}" for k, v in errors.items()))
    if not all(map(math.isfinite, errors.values())):
        return outcome("inconclusive", "오차가 표현 범위를 넘었다.", "입력 단위를 재검토한다.",
                       "현재 정밀도에서 모형 간 오차 비교가 불가능하다.")
    passed = [name for name, err in errors.items() if err <= atol]
    step.update(errors=errors, passed=passed)
    if first:
        if not passed:
            step["refit"] = True
            return outcome("running", f"최소 오차 {min(errors.values()):.6g}도 허용치 {atol:g}를 초과했다.",
                           "첫 유보점까지의 최근 두 점으로 재적합해 구간 의존성을 진단한다.")
        return outcome("running", f"{', '.join(passed)} 모형이 첫 예측 기준을 충족했다.",
                       f"재적합 없이 마지막 유보점 n={points[-1]['size']}에서 같은 기준으로 확인한다.")

    winners = [name for name in steps[1]["passed"] if name in passed]
    step["winners"] = winners
    if len(winners) == 1:
        name = winners[0]
        conclusion = (f"{name} 모형만 두 유보점에서 허용치 {atol:g}를 충족했다. "
                      f"절대 예측오차는 각각 {steps[1]['errors'][name]:.6g}, {errors[name]:.6g}이다.")
        return outcome("completed", "처음 고정한 모형 중 한 개만 두 예측을 통과했다.",
                       "검증을 종료한다. 참오차를 알려면 독립적인 기준값이 필요하다.", conclusion)
    if index == 4:
        best = min(v for k, v in errors.items() if k not in predictions)
        previous = min(errors[k] for k in predictions)
        reason = (f"마지막 점의 최소 오차는 초기 적합 {previous:.6g}, 최근 구간 적합 {best:.6g}이다. "
                  "재적합에는 독립 검증점이 하나뿐이다.")
    else:
        reason = (f"{', '.join(winners)} 모형이 모두 두 예측을 통과했다." if winners else
                  "두 유보점에서 모두 기준을 충족한 모형이 없다.")
    return outcome("inconclusive", reason, "더 큰 크기에서 별도의 검증점을 측정한다.",
                   reason + " 현재 자료로 모형을 하나로 정할 수 없다.")
