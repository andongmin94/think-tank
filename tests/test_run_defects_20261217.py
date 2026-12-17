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
