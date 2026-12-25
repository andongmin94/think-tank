"""The optional extension must reproduce ordinary calculations and pin its inputs."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _three_body as solver
import research
import three_body_convergence as three
import three_body_fast as fast

compiled = pytest.mark.skipif(not Path(fast.__file__).with_name(fast.BINARY).is_file(),
                              reason="optional native module not built")


def test_missing_module_does_not_silently_switch_to_python(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fast, "__file__", str(tmp_path / fast.FILES[0]))
    previous = solver._Hamiltonian.column, three.CODE
    assert fast.main(["convergence", "verify", str(tmp_path)]) == 2
    assert "가속 계산 파일" in json.loads(capsys.readouterr().err)["error"]
    assert (solver._Hamiltonian.column, three.CODE) == previous


@pytest.mark.parametrize("command", ["selection", "refinement"])
def test_three_body_only(command):
    with pytest.raises(SystemExit, match="2"):
        fast.main([command, "run", "project", "--bodies=2"])


@compiled
@pytest.mark.parametrize("masses, count", [([1, 2, 4], 1), ([1, 1, None], 2), ([1, 1, 1], 6)])
def test_same_column_and_work_under_each_symmetry(masses, count):
    potentials = {pair: dict(inverse=-0.75, linear=0.1, square=0.13) for pair in solver.PAIR_NAMES}
    h = solver._Hamiltonian(dict(masses=masses, potentials=potentials))
    rows = [h.function(row) for row in ((1.2, 0.4, 19), (1, 1, 1), (0.002, 1, 200))]
    expected = h.column(rows, rows[-1])
    assert h.elements == len(rows) * count
    previous = solver._Hamiltonian.column, three.CODE
    with fast.accelerated():
        assert h.column(rows, rows[-1]) == expected
        assert h.elements == 2 * len(rows) * count
        with pytest.raises(ValueError, match="images"):
            h.column(rows, (rows[0][0], rows[0][1] * 7))
        with pytest.raises(ArithmeticError, match="non-finite"):
            h.column(rows, (rows[0][0], [(float("nan"), 1.0, 0.0)]))
    assert (solver._Hamiltonian.column, three.CODE) == previous


@compiled
def test_fast_replay_and_followups_require_same_build(tmp_path, capsys):
    folder = str(tmp_path / "가속")
    assert research.main(["init", folder, "--question", "가속 검산"]) == 0
    args = ("--m1 1 --m2 1 --m3 inf --inverse12 1 --inverse13 -2 --inverse23 -2 "
            "--r-min 0.05 --r-max 10 --energy-tol .03 --distance-tol .08 --max-basis 30 "
            "--energy-unit Eh --length-unit a₀").split()
    assert fast.main(["convergence", "run", folder, *args]) == 0
    path = Path(folder) / three.STATE
    record = json.loads(path.read_bytes())
    assert set(record["code_sha256"]) == {*three.CODE, *fast.FILES}
    assert three.main(["verify", folder]) == 2
    assert "코드가" in capsys.readouterr().err
    for task in ("selection", "refinement"):
        assert fast.main([task, "run", folder]) == 0
        assert fast.main([task, "verify", folder]) == 0
    assert fast.main(["dissociation", folder, "--refined"]) == 0
    assert fast.main(["convergence", "verify", folder]) == 0
    assert json.loads(path.read_bytes()) == record
    record["code_sha256"][fast.BINARY] = "0" * 64
    path.write_text(json.dumps(record), encoding="utf-8")
    assert fast.main(["convergence", "verify", folder]) == 2
    assert "코드가" in capsys.readouterr().err
