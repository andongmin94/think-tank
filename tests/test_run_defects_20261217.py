"""Small defects from the serde and neumorphism-ui runs of 2026-12-17."""
import importlib
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _publication_checks as checks
import render_figure

editorial = importlib.import_module("editorial_checks")


def disclosed(acknowledgment: str) -> bool:
    article = "# T\n\n## Abstract\n\nA.\n\n## Acknowledgments\n\n" + acknowledgment + "\n\n## References\n\n[1] A. Author, \"T,\" 2024.\n"
    return next(i for i in checks.validate_manuscript(article, "ieee-software")["items"] if i["id"] == "ai_disclosure")["status"] == "passed"


@pytest.mark.parametrize("text,accepted", [
    ("The AI system Claude (Anthropic, model Fable 5.2) generated all sections; the authors reviewed them.", True),
    ("Claude drafted the introduction and the methods.", True),
    ("AI was used.", False),
    ("The authors thank Claude Shannon's readers for comments on the manuscript.", False),
    ("We used modern tools to improve the article.", False)])
def test_an_ai_disclosure_names_the_tool_what_it_did_and_where(text, accepted):
    assert disclosed(text) is accepted


def test_the_table_below_is_a_callout():
    text = "# T\n\n{}\n\nTable 1. Outcomes of the runs.\n\n| a | b |\n| - | - |\n| 1 | 2 |\n"
    suggestions = lambda body: {s["code"] for s in editorial.check_manuscript(text.format(body))["manual_review_suggestions"]}  # noqa: E731
    assert "caption_not_called_out" not in suggestions("The table below gives the outcomes.")
    assert "caption_not_called_out" not in suggestions("The following table gives the outcomes.")
    assert "caption_not_called_out" in suggestions("The table is large.")


def test_lang_is_accepted_after_the_subcommand(tmp_path):
    (tmp_path / "paper.md").write_text("# T\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(ROOT / "scripts/think_tank.py"), "check", "paper.md", "--venue", "ist", "--lang", "en"],
                            cwd=tmp_path, capture_output=True, encoding="utf-8", errors="replace", timeout=60, check=False)
    assert "unrecognized arguments" not in result.stderr and "Check: ist | paper.md" in result.stdout


def test_figure_text_sizes_name_widths_not_one_publisher(tmp_path):
    svg = tmp_path / "f.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="900" height="100" viewBox="0 0 900 100">'
                   '<text font-size="12">label</text></svg>', encoding="utf-8")
    report = render_figure.text_sizes(svg)
    assert report["warnings"] and "IEEE" not in " ".join(report["warnings"]) and "IEEE magazine layout" not in render_figure.__doc__


def test_placeholder_words_inside_code_are_not_placeholders():
    """vulture run: `TODO.md` in inline code failed the check for host-prepared venues."""
    from _prepared_checks import validate_prepared
    status = lambda text: next(i for i in validate_prepared(text, "ist")["items"] if i["id"] == "placeholders")["status"]  # noqa: E731
    assert status("# T\n\n## Abstract\n\nThe file `TODO.md` lists them.\n") == "passed"
    assert status("# T\n\n## Abstract\n\nTODO: write this.\n") == "failed"


def test_a_licence_is_recognised_however_its_file_wraps(tmp_path):
    """vulture's LICENSE.txt breaks the line inside "obtaining a copy"."""
    import _artifact_checks
    (tmp_path / "LICENSE.txt").write_text("Permission is hereby granted, free of charge, to any person obtaining a\n"
                                          "copy of this software\n", encoding="utf-8")
    assert _artifact_checks.detect_license(tmp_path)[0] == "MIT"


@pytest.mark.parametrize("message,foreign", [
    ("Bump hypothesis from 6.170.27 to 6.170.35\n\nThanks to Асим Мирза for this bug fix in the shrinker's reduction pass!", False),
    ("fix: 로그인 버그 수정 in AuthController", True),
    ("로그인 오류를 고쳤다", True),
    ("Fix login error", False)])
def test_a_commit_message_is_non_english_by_its_share_of_words(message, foreign):
    """pytest-asyncio cd91f8b: one name in another script marked an English message."""
    import _repository_history
    assert _repository_history._non_english(message) is foreign


def test_check_names_the_problem_when_given_a_folder(tmp_path):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/think_tank.py"), "--lang", "en", "check", str(tmp_path)],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=60, check=False)
    assert result.returncode == 2 and "is a folder" in result.stderr


def test_a_wide_figure_gets_no_one_column_warning(tmp_path):
    svg = tmp_path / "f.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="100" viewBox="0 0 600 100">'
                   '<text font-size="12">label</text></svg>', encoding="utf-8")
    assert render_figure.text_sizes(svg)["warnings"] and not render_figure.text_sizes(svg, wide=True)["warnings"]
