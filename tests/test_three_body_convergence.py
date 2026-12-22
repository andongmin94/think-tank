"""three-body-convergence.json: contents, identical particles, unbound problems and verification across environments."""

import json
import math
from pathlib import Path
import random
import subprocess
import sys
import types

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import _three_body as tb
import three_body_convergence as command

STATE = command.STATE
SPRINGS = ("--m1", 1, "--m2", 1, "--m3", 2, "--square12=0.5", "--square13=1", "--square23=1", "--r-min", 0.1, "--r-max", 5,
           "--energy-tol", 0.01, "--distance-tol", 0.02)
HELIUM = ("--m1", 1, "--m2", 1, "--m3", "inf", "--inverse12=1", "--inverse13=-2.0e0", "--inverse23=-2")


def call(script, *args):
    # -S matches the app: only the standard library may be needed.
    return subprocess.run([sys.executable, "-E", "-s", "-S", "-B", SCRIPTS / script, *map(str, args)],
                          capture_output=True, timeout=60)


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "3체 연구"
    assert call("research.py", "init", path, "--question", "세 입자의 에너지와 거리는 수렴했나?").returncode == 0
    return path


def run(project, *args):
    return call("three_body_convergence.py", "run", project, *args)


def load(project):
    def reject(value):
        raise ValueError(value)

    return json.loads((project / STATE).read_text(encoding="utf-8"), parse_constant=reject)


def verify(project, capsys):
    code = command.main(["verify", str(project)])
    out = capsys.readouterr()
    return code, json.loads(out.out or out.err)


def edit(project, change, other_environment=True):
    saved = load(project)
    if other_environment:
        saved["environment"]["python"] = "3.0.0"
    change(saved)
    (project / STATE).write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")


def test_study_is_saved_with_its_assumption_verified_and_not_overwritten(project):
    out = run(project, *SPRINGS, "--energy-unit", "Eh", "--length-unit", "a0", "--seed", 5)
    assert out.returncode == 0, out.stderr
    path, before = project / STATE, (project / STATE).read_bytes()
    saved = load(project)
    assert (saved["format"], saved["schema_version"], saved["status"]) == (command.FORMAT, 1, "completed")
    assert [(q["id"], q["unit"]) for q in saved["quantities"]] == [
        ("energy", "Eh"), ("rms_r12", "a0"), ("rms_r13", "a0"), ("rms_r23", "a0")]
    assert saved["quantities"][0]["error"]["upper"]["kind"] == "bound"
    assert saved["symmetry"]["identical_particles"] == [1, 2] and "단일항" in saved["symmetry"]["assumption"]
    assert json.loads(out.stdout)["assumption"] == saved["symmetry"]["assumption"]
    assert saved["input"]["settings"]["seed"] == 5
    ids = {c["id"] for c in saved["calculations"]}
    for q in saved["quantities"]:
        assert {e["calculation"] for e in q["evidence"]} <= ids and "보고한 값" in {e["note"] for e in q["evidence"]}
    checked = json.loads(call("three_body_convergence.py", "verify", project).stdout)
    assert checked["verified"] is True and checked["comparison"] == "exact"
    assert run(project, *SPRINGS).returncode == 2 and path.read_bytes() == before


def test_three_identical_particles_need_confirmation(project):
    same = ("--m1", 1, "--m2", 1, "--m3", 1, "--square12=1", "--square13=1", "--square23=1", "--r-min", 0.1, "--r-max", 5,
            "--energy-tol", 0.05, "--distance-tol", 0.05)
    out = run(project, *same)
    assert out.returncode == 2 and "--spatially-symmetric" in json.loads(out.stderr.decode(errors="replace"))["error"]
    assert not (project / STATE).exists()
    assert run(project, *SPRINGS, "--spatially-symmetric").returncode == 2
    assert run(project, *same, "--spatially-symmetric").returncode == 0
    assert load(project)["symmetry"]["confirmed_by_user"] is True
    assert load(project)["input"]["spatially_symmetric"] is True


@pytest.mark.parametrize("pair", ["12", "13", "23"])
def test_the_identical_pair_is_named_correctly(pair):
    other = ({"1", "2", "3"} - set(pair)).pop()
    problem = {"masses": [2.0 if str(i) == other else 1.0 for i in (1, 2, 3)],
               "potentials": {n: {"inverse": 0.0, "linear": 0.0, "square": 2.0 if n == pair else 1.0} for n in tb.PAIR_NAMES}}
    assert command._symmetry(problem, False)["identical_particles"] == [int(pair[0]), int(pair[1])]


@pytest.mark.parametrize("potential", [(), ("--inverse12=1", "--inverse13=1", "--inverse23=1"), ("--inverse13=-1",)])
def test_unbound_particles_have_no_converged_distance(project, potential):
    out = run(project, "--m1", 1, "--m2", 1.5, "--m3", 2, *potential, "--r-min", 0.1, "--r-max", 10, "--energy-tol", 0.03,
              "--distance-tol", 0.3, "--max-basis", 60)
    assert out.returncode == 0, out.stderr
    for q in load(project)["quantities"]:
        if q["id"] in ("rms_r12", "rms_r23"):
            assert q["verdict"] == "not_converged" and "묶인 상태가 아닐" in q["next_step"]


def test_verify_accepts_last_digits_only_from_another_environment(project, capsys):
    assert run(project, *SPRINGS).returncode == 0
    original = (project / STATE).read_text(encoding="utf-8")

    def last_digit(saved):
        for row in saved["calculations"]:
            for name, value in row["values"].items():
                row["values"][name] = math.nextafter(value, 9)
        for q in saved["quantities"]:
            q["value"] = math.nextafter(q["value"], 9)
            q["error"]["lower"]["value"] *= 1 + 1e-12

    edit(project, last_digit)
    code, found = verify(project, capsys)
    assert code == 0 and found["comparison"] == "within_rounding" and "3.0.0" in found["saved_environment"]
    (project / STATE).write_text(original, encoding="utf-8")
    edit(project, last_digit, other_environment=False)
    code, found = verify(project, capsys)
    assert code == 2 and "같은 환경" in found["error"]


@pytest.mark.parametrize("change", [
    lambda s: s["quantities"][0].update(value=s["quantities"][0]["value"] - 1e-8),
    lambda s: s["quantities"][2].update(value=s["quantities"][2]["value"] + 1e-5),
    lambda s: s["quantities"][1].update(verdict="inconclusive"),
    lambda s: s["quantities"][0]["error"]["lower"].update(value=s["quantities"][0]["error"]["lower"]["value"] / 2),
    lambda s: s["calculations"][-1]["values"].update(energy=s["calculations"][-1]["values"]["energy"] + 1e-8),
    lambda s: s["calculations"][-1]["roundoff"].update(energy=0.0),
    lambda s: s["symmetry"].update(assumption="없음"),
    lambda s: s.update(question="다른 질문"),
    lambda s: s["code_sha256"].update({"_three_body.py": "0" * 64}),
    lambda s: s["environment"].update(extra=1),
    lambda s: s["calculations"][0].update(values={}),
])
def test_verify_rejects_edits_even_from_another_environment(project, capsys, change):
    assert run(project, *SPRINGS).returncode == 0
    edit(project, change)
    code, found = verify(project, capsys)
    assert code == 2 and found["error"]


def test_another_basis_is_unconfirmed_instead_of_wrong(project, capsys, monkeypatch):
    # Widths in a very narrow range overlap almost completely. Then the last digit of exp decides between candidates.
    assert run(project, *HELIUM, "--r-min", 0.45, "--r-max", 0.585, "--energy-tol", 4e-3, "--distance-tol", 5e-3,
               "--max-basis", 60).returncode == 0
    rng = random.Random(99)
    library = types.SimpleNamespace(**{name: getattr(math, name) for name in dir(math)})
    library.exp = lambda x: math.nextafter(math.exp(x), rng.choice((0.0, math.inf)))
    monkeypatch.setattr(tb, "math", library)
    before = (project / STATE).read_bytes()
    code, _ = verify(project, capsys)
    assert code == 2  # The environment is the recorded one, so nothing may differ.
    monkeypatch.setattr(command, "_environment", lambda: {"python": "3.0.0", "platform": "other", "machine": "other"})
    code, found = verify(project, capsys)
    assert code == 3 and "틀렸다는 뜻은 아니지만" in found["unconfirmed"]
    assert (project / STATE).read_bytes() == before
    edit(project, lambda s: s["calculations"][0]["values"].update(energy=-2.0), other_environment=False)
    assert verify(project, capsys)[0] == 2  # An edit before the paths part is still wrong.


def test_mistakes_leave_no_file_and_get_a_readable_answer(project, tmp_path, capsys):
    code, found = verify(project, capsys)
    assert code == 2 and "순서로 실행하세요" in found["error"]
    tail = ("--energy-tol", 0.01, "--distance-tol", 0.02)
    assert run(project, *HELIUM, "--r-min", 5, "--r-max", 0.1, *tail).returncode == 2
    assert run(project, "--m1", "inf", "--m2", "inf", "--m3", 1, "--r-min", 0.1, "--r-max", 5, *tail).returncode == 2
    assert run(project, "--m1", "nan", "--m2", 1, "--m3", 1, "--r-min", 0.1, "--r-max", 5, *tail).returncode == 2
    assert run(tmp_path / "missing", *SPRINGS).returncode == 2
    assert not (project / STATE).exists()
