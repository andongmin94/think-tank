"""One experiment per call for finite, one-dimensional integrals.

Composite Simpson refinement and a 5-node Gauss–Legendre cross-check use
different grids. See NIST DLMF §§3.5(ii),(v) and Table 3.5.1.
"""

import ast
from itertools import pairwise
import math
import operator
import re
import sys


_FUNCTIONS = {name: getattr(math, name) for name in (
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "expm1", "log", "log1p", "log10", "sqrt", "erf",
)}
_FUNCTIONS.update(abs=abs, ln=math.log)
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.Pow: math.pow}
_NODES = ((0.0, 128 / 225), (0.5384693101056831, 0.47862867049936647),
          (0.906179845938664, 0.23692688505618908))
_MAX_N = 16384
_EXAMPLE = "식과 양 끝을 명시하세요. 예) 0부터 1까지 exp(-x*x) 적분 또는 integrate sin(x) from 0 to pi"


def matches(question: str) -> bool:
    return bool(re.search(r"적분|∫|\b(?:integrate|integral|integration)\b", question, re.I))


def _function(expr: str, variable: bool = True):
    """Interpret a short real-valued math expression with no Python execution."""
    if not re.fullmatch(r"[a-z0-9.+*/() -]{1,192}", expr):
        raise ValueError("식에는 x, 실수, pi, e, 산술 기호와 지원하는 수학 함수만 쓸 수 있습니다.")
    try:
        root = ast.parse(expr, mode="eval").body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError(_EXAMPLE) from exc
    if sum(1 for _ in ast.walk(root)) > 96:
        raise ValueError("수식이 너무 복잡합니다.")

    def build(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = float(node.value)
            if not math.isfinite(value):
                raise ValueError("유한한 실수 상수를 입력하세요.")
            return lambda x: value
        if isinstance(node, ast.Name):
            if node.id == "x" and variable:
                return lambda x: x
            if node.id in ("pi", "e"):
                return lambda x: math.pi if node.id == "pi" else math.e
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            child = build(node.operand)
            return child if isinstance(node.op, ast.UAdd) else lambda x: -child(x)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            op = _OPERATORS[type(node.op)]
            left, right = build(node.left), build(node.right)
            return lambda x: _finite(op(left(x), right(x)))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _FUNCTIONS and len(node.args) == 1 and not node.keywords):
            fn = _FUNCTIONS[node.func.id]
            arg = build(node.args[0])
            return lambda x: _finite(fn(arg(x)))
        raise ValueError("지원하지 않는 연산입니다. " + _EXAMPLE)

    return build(root)


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("유한한 실수 범위를 벗어났습니다.")
    return value


def _parse(question: str) -> dict:
    if len(question) > 512:
        raise ValueError(_EXAMPLE)
    text = " ".join(question.strip().lower().split())
    text = text.replace("π", "pi").replace("²", "^2").replace("³", "^3").replace("∫₀¹", "∫_0^1 ")
    symbol = re.fullmatch(r"∫_?([^\s^]+)\^([^\s]+)\s+(.+)", text)
    if symbol:
        lo, hi, integrand = symbol.groups()
        text = f"{integrand} from {lo} to {hi}"
    text = text.replace("−", "-").replace("×", "*").replace("÷", "/").replace("^", "**")
    text = text.rstrip("?.! ")
    text = re.sub(r"^(?:please )?(?:integrate |(?:definite )?integral (?:of )?|적분\s*[:：]?\s*)", "", text)
    text = re.sub(r"\s*(?:정적분|적분)(?:을|해|해줘|해 줘|해주세요|해 주세요|하라| 구해줘| 계산)?$", "", text)
    # A bound can be a constant expression, including a fraction of pi.
    front = re.fullmatch(r"(.+?)\s*(?:부터|에서)\s*(.+?)\s*까지(?:의)?\s+(.+)", text)
    back = re.fullmatch(r"(.+?)(?:을|를|\s+)\s*([^ ]+?)\s*(?:부터|에서)\s*(.+?)\s*까지", text)
    english = re.fullmatch(r"(.+?) from (.+?) to (.+)", text)
    bracket = re.fullmatch(r"(.+?)\s*(?:on|over|구간)?\s*\[([^,]+),([^\]]+)\](?:에서)?", text)
    prefix = re.fullmatch(r"from (.+?) to (.+?) of (.+)", text)
    if english or bracket or back:
        expr, lower, upper = (english or bracket or back).groups()
    elif front or prefix:
        lower, upper, expr = (front or prefix).groups()
    else:
        raise ValueError(_EXAMPLE)

    def normalize(s):
        return re.sub(r"(?<=\d)(?=pi\b|x\b)", "*", s.strip())

    expr = normalize(re.sub(r"(?:\s*dx|을|를)$", "", expr.strip()))
    _function(expr)
    try:
        a, b = (_finite(_function(normalize(s), False)(0.0)) for s in (lower, upper))
        span = _finite(b - a)
    except (ArithmeticError, ValueError) as exc:
        raise ValueError("적분 구간의 양 끝은 유한한 실수여야 합니다. " + _EXAMPLE) from exc
    if span == 0:
        raise ValueError("서로 다른 두 끝점을 지정하세요.")
    return {"expression": expr, "lower": a, "upper": b}


def plan(question: str, atol: float) -> dict:
    spec = _parse(question)
    a, b, expr = spec["lower"], spec["upper"], spec["expression"]
    return {
        "parameters": spec,
        "hypothesis": f"{expr}의 [{a:g}, {b:g}] 적분 추정치가 격자 세분과 교차 검산에서 안정된다.",
        "alternative": "같은 격자를 반복해 급격한 변화나 진동을 놓치면 다른 구적법의 추정치와 차이가 난다.",
        "plan": "내부 식의 부호가 바뀌는 지점을 찾아 구간을 나눈다. 합성 심프슨법으로 간격을 줄이고, 변화량이 작아지면 다른 분할의 5점 가우스–르장드르법으로 검산한다. "
                "값이 어긋나거나 기여한 표본이 부족하면 격자를 바꾼다. size는 실험별 함수 평가 횟수다.",
        "stop_when": f"격자 세분 전후의 차이와 두 방법 간 차이가 각각 {atol:g} 이하일 때 멈춘다. "
                     "변수식은 가중 기여율 제곱합의 역수가 3 이상이어야 한다. 절댓값 적분 차이가 허용치와 "
                     f"큰 쪽의 10%를 모두 넘으면 다시 측정한다. 심프슨법의 구간당 최대 분할 수는 {_MAX_N}이다.",
        "limitations": "유한 구간의 매끄러운 실함수에 대한 수치 추정이다. 두 공식의 일치가 참오차를 보증하지 않는다. "
                       "두 방법 모두 놓친 좁은 봉우리나 특이점이 있을 수 있다.",
    }


def _intervals(expr: str, a: float, b: float):
    """Look for internal zeros of shifts such as 2*x-c inside a narrow peak."""
    lower, upper = sorted((a, b))
    cuts = {lower, upper}
    if lower < 0 < upper:
        cuts.add(0.0)
    probes = 0
    root = ast.parse(expr, mode="eval").body
    for node in ast.walk(root):
        if node is root or not isinstance(node, ast.BinOp) or not isinstance(node.op, (ast.Add, ast.Sub)):
            continue
        if not any(isinstance(v, ast.Name) and v.id == "x" for v in ast.walk(node)):
            continue
        part = _function(ast.unparse(node))
        for left, right in pairwise(sorted(cuts)):
            if len(cuts) >= 10:
                break
            f_left, f_right = part(left), part(right)
            probes += 2
            if not (f_left < 0 < f_right or f_right < 0 < f_left):
                continue
            for _ in range(56):
                middle = left + (right - left) / 2
                if middle in (left, right):
                    break
                value = part(middle)
                probes += 1
                if value == 0:
                    break
                if (value < 0) == (f_left < 0):
                    left = middle
                else:
                    right = middle
            cuts.add(middle)
    return sorted(cuts, reverse=b < a), probes


def _samples(a: float, b: float, n: int, check: bool):
    """Generate pairs of nodes and weights on one subinterval."""
    if check:
        panels = n // 4 + 1
        spacing = (b - a) / panels
        nodes = [(0, _NODES[0][1])]
        for z, w in _NODES[1:]:
            nodes.extend(((-z, w), (z, w)))
        samples = ((a + (i + (1 + z) / 2) * spacing, spacing * w / 2)
                   for i in range(panels) for z, w in nodes)
    else:
        spacing = (b - a) / n
        samples = ((b if i == n else a + i * spacing,
                    spacing / 3 * (1 if i in (0, n) else 4 if i % 2 else 2)) for i in range(n + 1))
    return samples


def _evaluate(fn, cuts, n: int, check: bool):
    terms = []
    for x, weight in (item for a, b in pairwise(cuts) for item in _samples(a, b, n, check)):
        if weight == 0:
            raise ValueError("격자 간격이 표현 범위보다 작습니다.")
        try:
            terms.append(_finite(fn(x) * weight))
        except (ArithmeticError, ValueError) as exc:
            raise ValueError(f"x={x:.12g}에서 유한한 함수값을 계산할 수 없습니다.") from exc
    total = _finite(math.fsum(terms))
    mass = _finite(math.fsum(map(abs, terms)))
    # The effective number of weighted contributions catches peaks missed by almost every node.
    effective = 1 / math.fsum((term / mass) ** 2 for term in terms) if mass else 0.0
    return total, mass, effective, len(terms)


def step(parameters: dict, steps: list[dict], atol: float) -> dict:
    """Choose one experiment using the preceding measured change, then record it."""
    expr, a, b = (parameters[k] for k in ("expression", "lower", "upper"))
    fn = _function(expr)
    prev = steps[-1] if steps else None
    check = prev is not None and prev["request"] == "cross_check"
    n = prev["next_n"] if prev else 8
    if type(n) is not int or n % 2 or not 8 <= n <= _MAX_N:
        raise ValueError("잘못된 격자 조건입니다.")
    action = f"가우스–르장드르 검산 · {n // 4 + 1}구간" if check else f"심프슨법 · {n}분할"
    row = {"index": len(steps) + 1, "action": action, "method": "gauss5" if check else "simpson",
           "n": n, "points": [], "request": "stop", "next_n": n}
    status, conclusion = "running", ""
    try:
        cuts, probes = _intervals(expr, a, b)
        row["probe_evaluations"] = probes
        if len(cuts) > 2:
            row["breakpoints"] = cuts[1:-1]
            row["action"] += f"씩 · 구간 {len(cuts) - 1}개"
        if any(abs(y - x) / n < 8 * max(math.ulp(x), math.ulp(y)) for x, y in pairwise(cuts)):
            raise ValueError("끝점 근처에서 격자점을 구별하기 어렵습니다.")
        value, mass, effective, calls = _evaluate(fn, cuts, n, check)
        delta = _finite(abs(value - prev["estimate"])) if prev else None
    except (ValueError, ArithmeticError) as exc:
        text = f"적분값을 판정할 수 없습니다. {exc}"
        row.update(observation=str(exc), reason="유효한 수치 비교를 할 수 없습니다.",
                   next_step="정의역과 단위를 점검하고 필요한 경우 구간을 분리하세요.")
        return {"step": row, "status": "inconclusive", "conclusion": text}

    observation = f"적분 추정치 {value:.14g}, 함수 평가 {calls}회"
    if probes:
        observation += f", 내부 식 탐색 {probes}회"
    if prev:
        observation += f", 직전 값과 차이 {delta:.6g}"
    row.update(points=[{"size": calls, "value": value}], estimate=value, evaluations=calls,
               change=delta, observation=observation)
    row.update(absolute_mass=mass, effective_nodes=effective)
    sparse = (check and min(effective, prev["effective_nodes"]) < 3
              and re.search(r"\bx\b", expr) is not None)
    missed = check and abs(mass - prev["absolute_mass"]) > max(atol, 0.1 * max(mass, prev["absolute_mass"]))
    if 16 * sys.float_info.epsilon * mass > atol:
        status = "inconclusive"
        reason = "요청한 허용치보다 부동소수점 반올림 영향이 클 수 있습니다."
        next_step = "단위를 조정하거나 더 높은 정밀도로 다시 계산하세요."
        conclusion = reason
    elif check and delta <= atol and not (sparse or missed):
        status = "completed"
        reason = f"격자 세분 변화량 {prev['change']:.4g}와 방법 간 차이 {delta:.4g}가 모두 허용치 이내입니다."
        next_step = "정한 두 검증 조건을 충족해 계산을 종료합니다."
        conclusion = f"{expr}의 [{a:g}, {b:g}] 적분 추정치는 {value:.14g}입니다. {reason}"
    elif not check and prev and prev["method"] == "simpson" and delta <= atol:
        row["request"] = "cross_check"
        reason = "세분 전후 차이가 허용치 이하입니다. 같은 격자에서 놓친 변화를 확인합니다."
        next_step = "평가점이 다른 5점 가우스–르장드르법으로 검산합니다."
    elif n == _MAX_N:
        status = "inconclusive"
        reason = "최대 분할 수에서 두 검증 조건을 모두 충족하지 못했습니다."
        next_step = "구간을 분리하거나 수치 방법을 바꿔 검토하세요."
        conclusion = reason
    else:
        row["request"] = "refine"
        row["next_n"] = min(2 * n + (2 if check else 0), _MAX_N)
        if sparse:
            reason = "값을 뒷받침하는 유효 표본이 세 개 미만입니다. 좁은 영역을 놓쳤을 수 있습니다."
        elif missed:
            reason = "절댓값 적분 추정치가 방법에 따라 크게 다릅니다. 진동을 놓쳤을 수 있습니다."
        elif check:
            reason = "독립 검산이 어긋났습니다. 같은 점을 반복해서 관측하는 격자 패턴을 바꿉니다."
        elif not prev or prev["method"] != "simpson":
            reason = "격자 간격에 따른 차이를 구하려면 한 번 더 측정해야 합니다."
        else:
            reason = "세분 전후 차이가 허용치보다 큽니다."
        next_step = f"심프슨법으로 {row['next_n']}분할을 시도합니다."
    row.update(reason=reason, next_step=next_step)
    return {"step": row, "status": status, "conclusion": conclusion}
