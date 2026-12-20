"""A model supplies text, never an executable module or a measured value."""

import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _scholar_runtime as runtime


def test_computes_from_text_and_does_not_mutate_retained_evidence():
    program = """
def tokens(row):
    return row.get("title", "").strip().lower().replace(",", " ").split()

def experiment(papers):
    lengths = [len(tokens(p)) for p in papers if p["year"] is not None]
    words = {}
    for paper in papers:
        for tok in tokens(paper):
            words[tok] = words.get(tok, 0) + 1
    papers[0]["authors"].append("new name")
    papers[0]["title"] = "ignored"
    return {"mean":sum(lengths)/len(lengths), "distinct":len(words), "peak":max(words.values())}
"""
    papers = [{"title": "One, two two", "year": 2018, "authors": ["A"]}, {"title": "TWO", "year": 2020}]
    assert runtime.run(program, papers) == {"mean": 2, "distinct": 2, "peak": 3}
    assert papers[0]["authors"] == ["A"] and papers[0]["title"] == "One, two two"
    with pytest.raises(ValueError, match="KeyError"):
        runtime.run('def experiment(papers): return {"n": len(papers[0]["secret"])}', [{"secret": "private"}])


def test_branching_sequence_operations_and_helpers():
    code = """
def visits(trace, capacity):
    cache = []
    hits = 0
    for page in trace:
        if page in cache:
            hits += 1
            cache.remove(page)
        elif len(cache) == capacity:
            cache.pop(0)
        cache.append(page)
    return hits

def experiment(papers):
    data = [1, 2, 1, 3, 2, 1, 2]
    hits = [visits(data[i:] + data[:i], 2) for i in range(len(data))]
    return {"first": hits[0], "max": max(hits), "min": min(hits)}
"""
    assert runtime.run(code, []) == {"first": 2, "max": 4, "min": 2}


def test_counting_in_place_keeps_aliases_and_refuses_recursive_lists():
    code = """
def experiment(papers):
    counts = {"a": 0, "b": 0}
    values = [1, 2]
    ref = values
    for c in "aaab":
        counts[c] += 1
    values[1] *= counts["a"]
    values += [counts["b"]]
    return {"total":sum(ref)}
"""
    assert runtime.run(code, []) == {"total": 8}
    with pytest.raises(ValueError, match="Cyclic"):
        runtime.run("def experiment(papers):\n    values = []\n    values += [values]", [])


def test_math_and_nested_control_flow():
    code = """
def experiment(papers):
    data = {i: i**2 for i in range(1, 7)}
    pairs = []
    for key, item in data.items():
        if key == 2:
            continue
        if key >= 5:
            break
        pairs.append((key, item))
    total = sum(v for k, v in pairs if k > 0)
    x, y = sorted([math.pi, 2.0])
    diff = math.fsum(abs(a-b) for a,b in zip([1,2,3], [2,4,6]))
    return {"total":total, "sin": math.sin(y/x), "diff": diff, "threshold": 1 if 0 < x < y else 0}
"""
    result = runtime.run(code, [])
    assert result == {"total": 26, "sin": pytest.approx(1.0), "diff": 6, "threshold": 1}
    assert math.isfinite(result["sin"])


@pytest.mark.parametrize("body", [
    'return {"score": 1}', 'return {"bad": None}', 'return {"score": True}', 'return {}',
    'return {"value": float("inf")}', 'return {"value": math.log(-1)}', 'return {"big": 10**5000}',
    'return {"bad": 1 / 0}', 'return {"x": 2+3, "x": 6+7}', 'return {"x": (-1)**0.5}',
    'return {"size":len(range(10**12))}', 'return {"size":len("abc"*100000)}',
    'return {"x":len(("a"*4000).replace("a","b"*4000))}', 'return {"n":len([1]*10**8)}',
    'a=[]\n    a.append(a)\n    return {"size":len(a)}',
    'while True:\n        pass', 'return experiment(papers)', 'import os', 'return open("x")',
    'return (1).__class__', 'return getattr(papers, "append")', 'return {"x":eval("1")}',
    'return {"x":0}\n    import sys', 'return [v for v in range(1)]',
    'return {"x":len("{}".format(42))}', 'return {"bad":len("%100000s" % "a")}',
])
def test_invalid_sources_are_inconclusive(body):
    with pytest.raises(ValueError):
        runtime.run("def experiment(papers):\n    " + body, [])


def test_exhausted_loop_budget_and_input_limits(monkeypatch):
    monkeypatch.setattr(runtime, "_BUDGET", 40)
    with pytest.raises(ValueError, match="budget"):
        runtime.run("def experiment(papers):\n    for x in range(100):\n        pass", [])
    with pytest.raises(ValueError):
        runtime.run("x" * 20000, [])
    with pytest.raises(ValueError):
        runtime.run('def experiment(papers): return {"x":len(papers)}', [{}] * 11)
