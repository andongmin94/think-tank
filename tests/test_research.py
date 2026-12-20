"""Exercise the same file and process boundary used by a headless app."""

from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

CLI = Path(__file__).resolve().parents[1] / "scripts/research.py"
PROJECT = Path("결과 폴더/새 연구")
STATE = PROJECT / "research.json"


def call(root, command, *options, ok=True):
    result = subprocess.run([sys.executable, "-B", "-S", CLI, command, PROJECT, *options],
                            cwd=root, capture_output=True, timeout=15)
    if not ok:
        assert result.returncode != 0 and result.stderr and b"Traceback" not in result.stderr
        return
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def read(root):
    return json.loads((root / STATE).read_text(encoding="utf-8"))


def test_question_only_and_no_overwrite(tmp_path):
    call(tmp_path, "init", "--question", "   ", ok=False)
    call(tmp_path, "init", "--question", "어느 조건에서 달라질까?")
    assert read(tmp_path) == {"schema_version": 1, "question": "어느 조건에서 달라질까?",
                             "hypothesis": "", "status": "ready", "runs": []}
    before = (tmp_path / STATE).read_bytes()
    call(tmp_path, "init", "--question", "덮어쓰기", ok=False)
    assert (tmp_path / STATE).read_bytes() == before

    occupied = tmp_path / "other" / PROJECT
    occupied.mkdir(parents=True)
    (occupied / "keep.txt").write_bytes(b"keep")
    call(tmp_path / "other", "init", "--question", "unrelated", ok=False)
    assert (occupied / "keep.txt").read_bytes() == b"keep"
    assert not (occupied / "research.json").exists()


@pytest.fixture
def project(tmp_path):
    (tmp_path / PROJECT).mkdir(parents=True)
    call(tmp_path, "init", "--question", "수렴하는가?", "--hypothesis", "이산화 오차",
         "--alternative", "정밀도 제한", "--plan", "크기만 두 배로", "--stop-when", "예산 소진")
    return tmp_path


def test_midpoint_against_exact_error_and_budget(project):
    first = call(project, "run", "--demo")
    second = call(project, "run", "--demo", "--atol", "1e-12")
    state = read(project)
    assert state["status"] == "completed"
    assert (state["hypothesis"], state["alternative"], state["plan"], state["stop_when"]) == (
        "이산화 오차", "정밀도 제한", "크기만 두 배로", "예산 소진")
    run, capped = state["runs"]
    assert run["id"] == first["id"] != second["id"] == capped["id"]
    assert run["kind"] == "demo" and run["decision"] == "tolerance_met"
    assert run["code_sha256"] == hashlib.sha256(CLI.read_bytes()).hexdigest()
    assert run["created_at"] and run["python"] and run["platform"]
    assert [p["size"] for p in run["points"]] == [4, 8, 16, 32, 64, 128, 256, 512]
    assert run["metrics"]["evaluations"] == 1020
    errors = run["metrics"]["absolute_errors"]
    for point, error in zip(run["points"], errors, strict=True):
        exact_error = Fraction(1, 12 * point["size"] ** 2)
        assert Fraction(1, 3) - Fraction(point["value"]) == exact_error
        assert error == pytest.approx(float(exact_error), abs=5e-17, rel=0)
    assert errors[-1] <= run["conditions"]["atol"] == 1e-6 < errors[-2]
    assert capped["decision"] == "budget_reached"
    assert capped["points"][-1]["size"] == capped["conditions"]["max_size"] == 4096
    assert capped["metrics"]["absolute_errors"][-1] > 1e-12
    before = (project / STATE).read_bytes()
    assert call(project, "verify", "--run-id", run["id"])["verified"]
    assert call(project, "verify")["id"] == capped["id"]
    assert (project / STATE).read_bytes() == before


def test_reusing_input_path_preserves_each_run_and_verifies_original_bytes(project):
    source = project / "자료 원본.csv"
    original = b"\xef\xbb\xbfsize,value\r\n8,1.125\r\n2,1.5\r\n4,1.25e0\r\n"
    source.write_bytes(original)
    call(project, "run", "--input", source.name, "--atol", "0.25")
    first = read(project)["runs"][0]
    assert first["input"] == {"path": str(source), "sha256": hashlib.sha256(original).hexdigest()}
    assert first["points"] == [{"size": 2, "value": 1.5}, {"size": 4, "value": 1.25}, {"size": 8, "value": 1.125}]
    assert first["metrics"]["absolute_changes"] == [0.25, 0.125]
    assert first["decision"] == "check_reference"
    assert source.read_bytes() == original
    assert call(project, "verify", "--input", source)["csv_file_checked"]
    source.write_bytes(b"size,value\n1,-5\n2,-4\n4,-3.5\n")
    call(project, "run", "--input", source)
    call(project, "run", "--demo")
    runs = read(project)["runs"]
    assert [r["kind"] for r in runs] == ["csv", "csv", "demo"]
    assert len({r["id"] for r in runs}) == 3 and runs[0] == first
    assert runs[1]["input"]["sha256"] != first["input"]["sha256"]
    before = (project / STATE).read_bytes()
    assert not call(project, "verify", "--run-id", first["id"])["csv_file_checked"]
    call(project, "verify", "--run-id", first["id"], "--input", source, ok=False)
    call(project, "verify", "--input", source, ok=False)
    assert (project / STATE).read_bytes() == before


@pytest.mark.parametrize(("values", "decision"), [
    ([0], "insufficient"), ([1, 0], "insufficient"),
    ([2, 1, 1.5, 1.25], "oscillating"), ([0, 1, 3], "unstable"),
    ([0, 1, 2], "unstable"), ([1, 1, 1], "plateau"),
    ([1, 0.5, 0.25], "refine"), ([-1e308, 1e308, 1e308], "overflow"),
])
def test_csv_screening_without_a_reference(project, values, decision):
    source = project / "series.csv"
    source.write_text("size,value\n" + "".join(f"{2**i},{x}\n" for i, x in enumerate(values)), encoding="utf-8")
    call(project, "run", "--input", source)
    run = read(project)["runs"][0]
    assert run["decision"] == decision
    assert run["conditions"]["atol"] is None
    assert len(run["metrics"]["absolute_changes"]) == len(values) - 1
    assert "참오차" in run["conclusion"] and run["next_step"]
    assert "absolute_errors" not in run["metrics"]
    if decision in ("insufficient", "refine"):
        assert f"size={2**len(values)}" in run["next_step"]


def test_size_stays_readable_by_paper_factory(project):
    source = project / "sizes.csv"
    source.write_text(f"size,value\n{2**64 - 1},2\n", encoding="utf-8")
    call(project, "run", "--input", source)
    run = read(project)["runs"][0]
    assert run["points"] == [{"size": 2**64 - 1, "value": 2.0}]
    before = (project / STATE).read_bytes()
    source.write_text(f"size,value\n{2**64},2\n", encoding="utf-8")
    call(project, "run", "--input", source, ok=False)
    assert (project / STATE).read_bytes() == before


def test_failed_run_keeps_project_and_never_executes_input(project):
    call(project, "run", "--demo")
    before = (project / STATE).read_bytes()
    source = project / "input.csv"
    for options in [(), ("--demo", "--input", source), ("--input", source), ("--demo", "--atol", "nan")]:
        call(project, "run", *options, ok=False)
    for data in [b"", b"n,value\n1,2", b"size,value\n", b"size,value\n1,\xff",
                 b"size,value\n1,2\n1,3", b"size,value\n1,2,3", b"size,value\n1",
                 b"size,value\n1.5,2", b"size,value\n0,2", b"size,value\n-1,2",
                 b"size,value\n1,NaN", b"size,value\n1,inf", b"size,value\n1,1e999",
                 b"size,value\n1,__import__('pathlib').Path('executed').touch()"]:
        source.write_bytes(data)
        call(project, "run", "--input", source, ok=False)
        assert source.read_bytes() == data
    assert not (project / "executed").exists()
    assert (project / STATE).read_bytes() == before
    assert list((project / PROJECT).iterdir()) == [project / STATE]


def test_refuse_bad_state_and_concurrent_writer(project):
    target = project / STATE
    before = target.read_bytes()
    pending = target.with_name(".research.json.tmp")
    pending.write_bytes(b"another writer")
    call(project, "run", "--demo", ok=False)
    assert target.read_bytes() == before and pending.read_bytes() == b"another writer"
    pending.unlink()
    for broken in (b"{", b"{}", before.replace(b'"schema_version": 1', b'"schema_version": 2')):
        target.write_bytes(broken)
        call(project, "run", "--demo", ok=False)
        assert target.read_bytes() == broken and not pending.exists()


def test_verify_detects_changed_measurement(project):
    call(project, "run", "--demo")
    state = read(project)
    state["runs"][0]["points"][-1]["value"] = 0.0
    (project / STATE).write_text(json.dumps(state), encoding="utf-8")
    before = (project / STATE).read_bytes()
    call(project, "verify", ok=False)
    assert (project / STATE).read_bytes() == before
