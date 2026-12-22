"""convergence.json: contents, separation from exact answers and read-only verification."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
QUESTION = "쿨롱 바닥상태의 에너지와 반지름은 수렴했나?"


def call(script, *args):
    # -S matches the app: only the standard library may be needed.
    return subprocess.run([sys.executable, "-E", "-s", "-S", "-B", SCRIPTS / script, *map(str, args)],
                          capture_output=True, timeout=60)


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "2체 연구"
    assert call("research.py", "init", path, "--question", QUESTION).returncode == 0
    return path


def run(project, low, high, *extra):
    return call("convergence.py", "run", project, "--mu", 1, "--inverse", -1, "--r-min", low, "--r-max", high,
                "--energy-tol", 1e-4, "--radius-tol", 1e-3, *extra)


def reject(value):
    raise ValueError(value)


def test_converged_study_is_saved_verified_and_not_overwritten(project):
    before = (project / "research.json").read_bytes()
    out = run(project, 0.5, 5, "--energy-unit", "Eh", "--length-unit", "a0")
    assert out.returncode == 0, out.stderr
    path = project / "convergence.json"
    data = path.read_bytes()
    saved = json.loads(data, parse_constant=reject)
    assert (saved["schema_version"], saved["question"], saved["status"]) == (1, QUESTION, "completed")
    energy, radius = saved["quantities"]
    assert (energy["id"], energy["unit"], radius["id"], radius["unit"]) == ("energy", "Eh", "rms_radius", "a0")
    assert energy["value"] - energy["error"]["lower"]["value"] <= -0.5 <= energy["value"] + energy["error"]["upper"]["value"]
    assert (energy["error"]["lower"]["kind"], energy["error"]["upper"]["kind"]) == ("estimate", "bound")
    assert {radius["error"][side]["kind"] for side in ("lower", "upper")} == {"estimate"}
    assert "처음 폭 범위" in energy["reason"]["message"]  # The first plateau broke in a later check.
    ids = [c["id"] for c in saved["calculations"]]
    assert len(set(ids)) == len(ids) == sum(c["cost"]["solves"] for c in saved["calculations"])
    for quantity in saved["quantities"]:
        assert len(quantity["evidence"]) >= 4 and {e["calculation"] for e in quantity["evidence"]} <= set(ids)
        assert quantity["verdict"] == "converged" and quantity["next_step"] == ""
    text = data.decode("utf-8")
    assert "reference" not in text and "score" not in text and "outcome" not in text
    assert json.loads(call("convergence.py", "verify", project).stdout)["verified"] is True
    assert run(project, 0.5, 5).returncode == 2
    assert path.read_bytes() == data and (project / "research.json").read_bytes() == before


def test_unconverged_energy_keeps_only_its_upper_bound(project):
    assert run(project, 0.5, 2, "--max-basis", 8).returncode == 0
    saved = json.loads((project / "convergence.json").read_text(encoding="utf-8"))
    energy, radius = saved["quantities"]
    assert saved["status"] == "budget_exhausted"
    assert energy["verdict"] == radius["verdict"] == "not_converged"
    assert energy["error"]["lower"] is None and energy["error"]["upper"]["kind"] == "bound"
    assert radius["error"] is None
    assert energy["next_step"] and radius["next_step"]


def test_first_range_note_names_a_calculation_in_that_range(project):
    assert run(project, 0.02, 200).returncode == 0
    saved = json.loads((project / "convergence.json").read_text(encoding="utf-8"))
    labels = {c["id"]: c["label"] for c in saved["calculations"]}
    for quantity in saved["quantities"]:
        noted = [e["calculation"] for e in quantity["evidence"] if e["note"] == "처음 폭 범위에서 얻은 값"]
        assert len(noted) == 1 and "0.02~200" in labels[noted[0]]


def test_verify_rejects_edits(project):
    assert run(project, 0.1, 10).returncode == 0
    path = project / "convergence.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["quantities"][0]["value"] += 1e-9
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert call("convergence.py", "verify", project).returncode == 2


def test_first_use_mistakes_get_a_readable_answer(project, tmp_path):
    # Verify before run. A console without Korean gets escapes, which are the same JSON.
    for encoding in ("utf-8", "cp1252"):
        out = subprocess.run([sys.executable, "-s", "-S", "-B", SCRIPTS / "convergence.py", "verify", project],
                             capture_output=True, timeout=60, env={**os.environ, "PYTHONIOENCODING": encoding})
        text = out.stderr.decode(encoding)
        assert out.returncode == 2 and ("\\u" in text) == (encoding == "cp1252")
        assert "순서로 실행하세요" in json.loads(text)["error"]
    assert json.loads(run(tmp_path / "missing", 0.1, 10).stderr.decode(errors="replace"))["error"].startswith("research.json")
    out = call("convergence.py", "run", project, "--mu", 0.7, "--inverse=-5e-1", "--linear", 0.2, "--r-min", 0.5,
               "--r-max", 5, "--energy-tol", 1e-4, "--radius-tol", 1e-3)
    assert out.returncode == 0, out.stderr


def test_invalid_conditions_leave_no_file(project):
    assert run(project, 5, 0.5).returncode == 2
    assert run(project, 0.1, "nan").returncode == 2
    assert not (project / "convergence.json").exists()
