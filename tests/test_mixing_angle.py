"""Compare the finite cutoff formula, the infinite integral, and the recorded study."""

import json
import math
from pathlib import Path
import subprocess
import sys


def test_stable_grid_can_hide_an_integration_cutoff(tmp_path):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    project = tmp_path / "두 준위 비교"
    out = subprocess.run([sys.executable, "-B", "-S", scripts / "mixing_angle.py", project],
                         capture_output=True, check=True, timeout=15)
    checks = [row for row in map(json.loads, out.stdout.splitlines()) if "within_target" in row]
    assert [row["within_target"] for row in checks] == [False, True]
    study = json.loads((project / "research.json").read_text(encoding="utf-8"))
    assert len(study["runs"]) == 2
    for cutoff, run, check in zip((4, 24), study["runs"], checks, strict=True):
        assert run["id"] == check["id"]
        assert run["decision"] == "check_reference"
        assert check["cutoff"] == cutoff
        # Integral by parts. This checks the numerical result independently of the sum.
        integral = 2 - (cutoff**2 + 2 * cutoff + 2) * math.exp(-cutoff)
        expected = math.degrees(math.atan(0.1 * integral)) / 2
        assert math.isclose(run["points"][-1]["value"], expected, abs_tol=1e-6)
