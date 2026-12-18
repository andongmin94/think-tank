"""One command builds the folder of an independent reader.

vulture run, 2026-12-17: such folders were assembled by hand seven times, and
one omission cost a verifier pass.
"""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import research_workspace as workspace
from _handover import hand_over


@pytest.fixture
def work(tmp_path):
    root = tmp_path / "work"
    for name in ("paper.md", "claims.json", "bundle-plan.json", "venue-selection.md", "source-snapshot/sources/a.py",
                 "source-snapshot-all/sources/b.py", "history/log.txt", "records/issue-7.txt", "records-2/pr-8.txt",
                 "literature/page.txt", "measurements/run.log", "notes/research-checks.md", "design/study-design.md",
                 "design/design-review.json", "review/paper-reviewed.md", "review/review.json", "evidence/evidence.json",
                 "checks/claims-draft.json", "checks/claims-to-verify.json", "checks/claim-verification.json",
                 "checks/run-paragraphs.md", "figures/f.png", "tools/build.py"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"manuscript": "paper.md"}' if name == "claims.json" else "x", encoding="utf-8")
    return root


def files(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


def test_each_role_gets_its_sources_and_not_what_would_lead_it(work, tmp_path):
    sources = ["history/log.txt", "measurements/run.log", "records-2/pr-8.txt", "records/issue-7.txt",
               "source-snapshot-all/sources/b.py", "source-snapshot/sources/a.py"]
    hand_over(work, "challenger", tmp_path / "c")
    assert files(tmp_path / "c") == sorted([*sources, "design/study-design.md"])
    hand_over(work, "reviewer", tmp_path / "r")
    assert files(tmp_path / "r") == sorted([*sources, "literature/page.txt", "review/paper-reviewed.md", "figures/f.png"])
    result = hand_over(work, "verifier", tmp_path / "v", claims="checks/claims-to-verify.json", include=["checks/run-paragraphs.md"])
    assert files(tmp_path / "v") == sorted([*sources, "literature/page.txt", "checks/claims-to-verify.json", "checks/run-paragraphs.md"])
    assert {"claims.json", "paper.md", "notes", "design", "review", "evidence"} <= set(result["withheld_from_this_role"])
    assert result["not_copied"] == ["figures", "tools", "venue-selection.md"]
    assert "venue-selection.md" in hand_over(work, "reviewer", tmp_path / "r2")["withheld_from_this_role"]


@pytest.mark.parametrize("role,claims,include", [
    ("verifier", "checks/claims-to-verify.json", ["paper.md"]),
    ("verifier", "checks/claims-to-verify.json", ["claims.json"]),
    ("verifier", "checks/claims-to-verify.json", ["checks/claim-verification.json"]),
    ("verifier", "checks/claims-draft.json", []),
    ("verifier", None, []),
    ("challenger", None, ["notes/research-checks.md"]),
    ("challenger", None, ["literature"]),
    ("reviewer", None, ["design/study-design.md"]),
    ("reviewer", None, ["review/review.json"]),
    ("reviewer", "checks/claims-to-verify.json", []),
    ("reviewer", None, ["../outside.txt"])])
def test_withheld_files_are_refused_and_nothing_is_written(work, tmp_path, role, claims, include):
    with pytest.raises(ValueError):
        hand_over(work, role, tmp_path / "out", claims=claims, include=include)
    assert not (tmp_path / "out").exists()


def test_the_command_prints_what_it_left_out(work, tmp_path, capsys):
    assert workspace.main(["handover", "--root", str(work), "--role", "challenger", "--output-dir", str(tmp_path / "c")]) == 0
    out = capsys.readouterr().out
    assert '"withheld_from_this_role"' in out and '"notes"' in out


def test_the_whole_workspace_is_not_a_further_file(work, tmp_path):
    with pytest.raises(ValueError, match="relative to the root"):
        hand_over(work, "reviewer", tmp_path / "r", include=["."])
    assert not (tmp_path / "r").exists()


def test_a_reader_folder_copies_paths_past_the_windows_limit(work, tmp_path):
    """validate-pyproject run, 2026-12-18: captured test fixtures nested past 260 characters stopped the copy."""
    deep = work / "source-snapshot-all" / "sources" / "/".join(["very-long-folder-name-for-a-fixture"] * 8) / "case.toml"
    import os
    os.makedirs("\\\\?\\" + str(deep.parent) if os.name == "nt" else deep.parent, exist_ok=True)
    with open("\\\\?\\" + str(deep) if os.name == "nt" else deep, "w", encoding="utf-8") as handle:
        handle.write("x")
    result = hand_over(work, "challenger", tmp_path / "c")
    assert result["file_count"] == 8
