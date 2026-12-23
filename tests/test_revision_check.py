"""Check revision warnings, not the truth or scientific meaning of a sentence."""

import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import revision_check as review


def test_wrapping_and_line_endings_do_not_change_marks():
    before = "\ufeff처음 3.5와 [S3] \r\n\r\n| 값 | 2 |\r\n|:---|---:|"
    after = "다시 계산한 값은 3.5와\n[S3]\n\n|값|2|\n| --- | --- |"
    assert review.compare(before, after) == {"original_marks": 3, "edited_marks": 3, "total": 0, "changes": []}


@pytest.mark.parametrize(("before", "after", "kind"), [
    ("−3.55e-07", "3.55e-07", "number"), ("3.5%", "3.5", "number"), ("1,234", "1,224", "number"),
    ("10⁻⁸", "10⁸", "number"), ("[S3]", "[S2]", "citation"), ("[1, 2–4]", "[1, 2–5]", "citation"),
    (r"\cite{foo}", r"\cite{bar}", "citation"), ("[@doe]", "[@roe]", "citation"),
    ("$R=K$", "$R=-K$", "formula"), (r"\(a+b\)", r"\(b+a\)", "formula"),
    ("$$\na+b\n$$", "$$\na-b\n$$", "formula"),
    ("https://example.org/aa", "https://example.org/bb", "link"),
    ("10.1000/alpha", "10.1000/beta", "link"),
    ("3.5 mg", "3.5 kg", "number"), ("3.5 °C", "3.5 K", "number"),
    ("12 ÷ 4", "12 × 4", "operator"), ("2 < 3", "2 ≥ 3", "operator"),
    ("| 온도 | 10 | K |", "| 시간 | 10 | K |", "table"),
    ("| A | 3 | 5 |", "| A | 5 | 3 |", "table"),
])
def test_changes_have_real_line_locations(before, after, kind):
    result = review.compare("제목\n" + before + "\n끝", "제목\n\n" + after + "\n끝")
    change, = result["changes"]
    assert (change["kind"], change["old_line"], change["new_line"]) == (kind, 2, 3)
    assert change["old"] != change["new"]


def test_unpaired_edits_are_not_assigned_to_unrelated_lines():
    removed = review.compare("1\n[S42]\n3", "1\n3")["changes"]
    assert removed == [{"kind": "citation", "old": "[S42]", "new": None, "old_line": 2, "new_line": None}]
    added = review.compare("", "0.01\n0.02")["changes"]
    assert added[0]["old_line"] is None and added[1]["new_line"] == 2


def test_compact_output_retains_change_and_total():
    row = "| " + "a" * 300 + " | 12 | " + "b" * 300 + " |"
    result = review.compare(row, row.replace("12", "13"))
    old = result["changes"][0]["old"]
    assert len(old) <= 162 and "12" in old
    many = review.compare("", "1\n" * 154)
    assert many["total"] == 154 and len(many["changes"]) == 100


def test_repeated_numbers_do_not_hide_or_multiply_a_correction():
    original = "0\n" * 650
    result = review.compare(original, original[:200] + "1" + original[201:])
    assert result["total"] == 1 and result["changes"][0]["new_line"] == 101
    result = review.compare(original, original[:200] + "1\n" + original[200:])
    assert result["total"] == 1 and result["changes"][0]["old"] is None
    assert review.compare("2 × 3.5 mg", "2×3.5mg")["total"] == 0


def test_cli_reads_both_sources_without_writing(tmp_path, capsys, monkeypatch):
    a, b = tmp_path / "검산.md", tmp_path / "편집.md"
    a.write_bytes("표본 [S5]\r\n".encode())
    b.write_bytes("표본 [S8]\n".encode())
    before = [a.read_bytes(), b.read_bytes()]
    assert review.main([str(a), str(b)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["total"] == 1 and [a.read_bytes(), b.read_bytes()] == before
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"original": "표본 [S5]", "edited": "표본 [S8]"})))
    assert review.main(["--stdin"]) == 0
    assert json.loads(capsys.readouterr().out) == report
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"original": null}'))
    assert review.main(["--stdin"]) == 2
    assert "error" in json.loads(capsys.readouterr().err)
