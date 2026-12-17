"""Rules of the ledger and the claim lists that the serde and neumorphism-ui runs of 2026-12-17 ran into.

Both agents wrote their own ledger builders because a source quote had to equal
whole lines (84 of 122 bindings failed on a first run), found the 35-word limit
only from the error, and reworded sentences of the paper to get an author
statement accepted. Verification then added the same run condition to sentence
after sentence, because the verifier saw each one alone.
"""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import research_workspace as workspace
import submission_support as support

SOURCE = ("RECORD: example/project issue #7\n"
          "\n"
          "The fallback is to patch the crate so that it always\n"
          "builds from source, which costs a few seconds.\n"
          "The fallback is fine.\n")


def bindings(tmp_path, source):
    root = tmp_path / "work"
    root.mkdir(exist_ok=True)
    (root / "paper.md").write_text("# T\n\nA packager patched the crate.\n", encoding="utf-8")
    (root / "issue-7.txt").write_text(SOURCE, encoding="utf-8", newline="\n")
    ledger = root / "claims.json"
    ledger.write_text(json.dumps({"manuscript": "paper.md", "claims": [{
        "id": "C1", "claim": "A packager patched the crate.", "kind": "source_declared",
        "manuscript_quote": "A packager patched the crate.", "sources": [{"path": "issue-7.txt", **source}]}]}), encoding="utf-8")
    output = tmp_path / ("evidence-%d" % len(list(tmp_path.iterdir())))
    workspace.evidence(root, ledger, output)
    return json.loads((output / "evidence.json").read_text(encoding="utf-8"))["claims"][0]["sources"][0]


@pytest.mark.parametrize("source,lines,issues", [
    # Part of a line, and a passage that the file wraps over two lines.
    ({"start_line": 3, "end_line": 3, "quote": "patch the crate"}, (3, 3), []),
    ({"start_line": 3, "end_line": 4, "quote": "it always builds from source"}, (3, 4), []),
    # Literal text, but not in the lines that are named.
    ({"start_line": 5, "end_line": 5, "quote": "patch the crate"}, (5, 5), ["source_quote_mismatch"]),
    ({"start_line": 3, "end_line": 3, "quote": "it always builds from source"}, (3, 3), ["source_quote_mismatch"]),
    ({"start_line": 3, "end_line": 3, "quote": "patch the crates"}, (3, 3), ["source_quote_mismatch"]),
    # Without line numbers the quote has to stand once; the report then names its lines.
    ({"quote": "it always builds from source"}, (3, 4), []),
    ({"quote": "The fallback is"}, (None, None), ["source_quote_ambiguous"]),
    ({"quote": "never written"}, (None, None), ["source_quote_mismatch"])])
def test_a_source_quote_is_literal_text_of_the_named_lines(tmp_path, source, lines, issues):
    witness = bindings(tmp_path, source)
    assert (witness["start_line"], witness["end_line"]) == lines and witness["issues"] == issues


def test_a_witness_names_both_lines_or_neither(tmp_path):
    with pytest.raises(ValueError, match="start_line and end_line"):
        bindings(tmp_path, {"start_line": 3, "quote": "patch the crate"})


def problems(tmp_path, paper, *entries):
    manuscript, claims = tmp_path / "p.md", tmp_path / "c.json"
    manuscript.write_text(paper, encoding="utf-8")
    claims.write_text(json.dumps(list(entries)), encoding="utf-8")
    return str(workspace.check_claims(manuscript, [claims])["problems"])


def test_names_and_versions_do_not_count_towards_the_length_of_a_claim(tmp_path):
    paper = "# T\n\nThe crate ships a binary [1].\n\n## References\n\n[1] A. Author, \"A long title,\" 2023.\n"
    entry = {"id": "V1", "manuscript_quote": "The crate ships a binary [1]."}
    named = ("In serde-rs/serde at commit 3fa6ac2f0e1b9c77, `serde_derive` 1.0.184 on crates.io holds the file "
             "serde_derive-x86_64-unknown-linux-gnu, built by precompiled/build.sh for x86_64-unknown-linux-gnu, "
             "and src/lib_precompiled.rs runs that file for each derive call in place of code built from source (tag v1.0.184, 2023-08-05, #2514).")
    assert len(named.split()) > workspace.CLAIM_WORDS and "over 35 words" not in problems(tmp_path, paper, {**entry, "claim": named})
    plain = " ".join(["word"] * 36) + "."
    assert "over 35 words" in problems(tmp_path, paper, {**entry, "claim": plain})
    assert "over 35 words" not in problems(tmp_path, paper, {
        "id": "R1", "type": "reference", "claim": plain, "manuscript_quote": "[1] A. Author, \"A long title,\" 2023."})


@pytest.mark.parametrize("sentence,reason,refused", [
    ("The article does not judge the maintainers.", "author statement: scope", False),
    ("No comparison of build times is attempted here.", "author statement: scope", False),
    ("The writers have no relation to the project.", "author statement", False),
    ("The drafting agent chose all episodes.", "author statement: AI use", False),
    ("The package was not run on macOS.", "author statement: runs", False),
    ("Table 2 shows which check answers each question.", "pointer to the table", False),
    ("Table 2 lists all checks; the authors made it from the logs.", "author statement", False),
    # About the project, whatever the label says.
    ("It never deletes user files.", "author statement", True),
    ("Every generated file is checked against its recorded hash.", "author statement", True),
    ("The release was tested on Linux.", "author statement", True),
    ("The crate ships a binary for one target only.", "author statement", True),
    ("The authors read 96 commits.", "author statement", True)])
def test_an_author_statement_is_told_by_what_it_is_about_not_by_one_phrase(sentence, reason, refused):
    assert (workspace._dismissal_problem(sentence, reason, set(), "# A\n\n" + sentence + "\n") is not None) is refused


PAPER = ("# T\n\n## Setup\n\nEach run started from a fresh clone with `--frozen-lockfile` set.\n\n"
         "## Results\n\nThe build passed in 4 of 5 projects.\n")
SETUP = {"id": "V1", "claim": "Each run of the comparison started from a fresh clone with `--frozen-lockfile` set.",
         "manuscript_quote": "Each run started from a fresh clone with `--frozen-lockfile` set."}
RESULT = {"id": "V2", "claim": "The build passed in 4 of the 5 projects of the comparison.",
          "manuscript_quote": "The build passed in 4 of 5 projects."}


def test_a_claim_may_lean_on_a_passage_the_article_states_once_if_that_passage_is_checked_too(tmp_path):
    context = "Each run started from a fresh clone with `--frozen-lockfile` set."
    assert problems(tmp_path, PAPER, SETUP, {**RESULT, "context": context}) == "[]"
    assert "not a passage of the manuscript" in problems(tmp_path, PAPER, SETUP, {**RESULT, "context": "Each run was clean."})
    # Leaning on a passage that no claim quotes would let a condition pass unchecked.
    assert "has to be verified too" in problems(tmp_path, PAPER, {**RESULT, "context": context})
    sent = tmp_path / "sent.json"
    (tmp_path / "c.json").write_text(json.dumps([SETUP, {**RESULT, "context": context}]), encoding="utf-8")
    workspace.check_claims(tmp_path / "p.md", [tmp_path / "c.json"], output=sent)
    assert json.loads(sent.read_text(encoding="utf-8"))[1]["context"] == context


def test_changing_the_stated_passage_reopens_the_claims_judged_with_it(tmp_path):
    context = "Each run started from a fresh clone with `--frozen-lockfile` set."
    paper, record = tmp_path / "paper.md", tmp_path / "v.json"
    verdicts = [{**SETUP, "verdict": "correct", "sentences": [SETUP["manuscript_quote"]]},
                {**RESULT, "verdict": "correct", "context": context, "sentences": [RESULT["manuscript_quote"]]}]
    record.write_text(json.dumps(verdicts), encoding="utf-8")
    rows, papers = [{"source": record, "path": "v.json"}], [{"source": paper, "path": "paper.md"}]
    paper.write_text(PAPER, encoding="utf-8")
    assert support._verification_findings(rows, papers)["open"] == []
    paper.write_text(PAPER.replace("a fresh clone", "the same clone"), encoding="utf-8")
    opened = support._verification_findings(rows, papers)["open"]
    assert any("V2 was judged with a passage" in item for item in opened)
    # A recheck with the passage as it now stands closes it again.
    changed = "Each run started from the same clone with `--frozen-lockfile` set."
    record.write_text(json.dumps([*verdicts,
                                  {**SETUP, "id": "W1", "rechecks": "V1", "verdict": "correct", "manuscript_quote": changed, "sentences": [changed]},
                                  {**RESULT, "id": "W2", "rechecks": "V2", "verdict": "correct", "context": changed,
                                   "sentences": [RESULT["manuscript_quote"]]}]), encoding="utf-8")
    assert not any("judged with a passage" in item for item in support._verification_findings(rows, papers)["open"])
