"""Compare two integration cutoffs in a synthetic two-level system.

H = [[1, V], [V, -1]] in arbitrary units. The mixing convention is the
one in MIT 5.61 (Fall 2017), lectures 13–14, section II, with half-gap 1.
The coupling below is an illustrative choice, unrelated to any measured system.
"""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import research


def angle(coupling: float) -> float:
    return math.degrees(math.atan(coupling)) / 2


def estimate(cutoff: int, density: int) -> float:
    """Midpoint sum for V = 0.1 integral of x² exp(-x) from 0 to cutoff."""
    nodes = ((i + 0.5) / density for i in range(cutoff * density))
    coupling = 0.1 * math.fsum(x * x * math.exp(-x) for x in nodes) / density
    return angle(coupling)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="New or empty study folder")
    project = parser.parse_args().project.absolute()
    reference = angle(0.1 * math.factorial(2))  # Exact integral on [0, infinity).
    tolerance = 1e-5  # Degrees
    generator = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if research.main([
        "init", str(project),
        "--question", "두 준위 모형 · 격자를 촘촘히 하면 혼합각의 오차도 충분히 작아질까?",
        "--hypothesis", f"합성 실험에서 적분 상한이 작으면 격자를 세분해도 기준각 {reference:.8f}°와 차이가 남는다.",
        "--alternative", "격자 간격만 줄여도 목표 오차에 도달한다.",
        "--plan", "합성 예제. 단위 길이당 분할 수(size)를 8에서 256까지 두 배씩 늘려 각도(°)를 계산한다. "
                  f"같은 간격에서 적분 상한 4와 24를 비교한다. mixing_angle.py SHA-256 {generator}",
        "--stop-when", f"마지막 두 변화량과 최종 기준각({reference:.10f}°) 대비 오차가 각각 {tolerance:g}° 이하인지 확인한다.",
    ]):
        return 2

    for cutoff in (4, 24):
        path = project / f"cutoff-{cutoff}.csv"
        with path.open("x", encoding="utf-8", newline="") as stream:
            table = csv.writer(stream)
            table.writerow(["size", "value"])
            for density in (8, 16, 32, 64, 128, 256):
                table.writerow([density, estimate(cutoff, density)])
        if research.main(["run", str(project), "--input", str(path), "--atol", str(tolerance)]):
            return 2
        run = json.loads((project / "research.json").read_text(encoding="utf-8"))["runs"][-1]
        error = abs(run["points"][-1]["value"] - reference)
        settled = max(run["metrics"]["absolute_changes"][-2:]) <= tolerance
        print(json.dumps({"id": run["id"], "cutoff": cutoff, "reference_deg": reference,
                          "absolute_error_deg": error, "within_target": settled and error <= tolerance}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
