"""Numerical results shared by the three research methods and the article renderer."""
from math import isfinite


def number(v, digits=4):
    if v is None:
        return "NA"
    if not isfinite(v):
        raise ValueError("Measurements must be finite")
    if v == 0:
        return "0"
    return f"{v:.{digits}f}" if abs(v) >= .5 * 10**-digits else f"{v:.3g}"


def ratio(n, d):
    return f"{n}/{d}" if d else "NA"


def table(title, columns, rows, note):
    result = [[str(v) for v in row] for row in rows]
    if not result or not columns or any(len(row) != len(columns) for row in result):
        raise ValueError("Incomplete measurement table")
    if any(not v or "|" in v or not v.isprintable() for row in [columns,*result] for v in row):
        raise ValueError("Use plain text cells")
    return dict(title=title, columns=columns, rows=result, note=note)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def positive(v):
    return type(v) in (float, int) and 0 < v < float("inf")


def interval(x):
    limits = (x or {}).get("interval")
    return "withheld" if not limits else " to ".join(map(number, limits))
