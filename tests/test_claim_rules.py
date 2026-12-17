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


def dismissal(sentence, reason, text=None):
    text = text or "# A\n\n" + sentence + "\n"
    if workspace._dismissal_problem(sentence, reason, set(), text) is not None:
        return "refused"
    return "listed" if workspace._dismissal_doubt(sentence, reason, set(), text) else "clean"


@pytest.mark.parametrize("sentence,reason,outcome", [
    ("The article does not judge the maintainers.", "author statement: scope", "clean"),
    ("This draft, its figure, its fixture and its run scripts were produced by Claude Fable 5.2.", "author statement", "clean"),
    ("Table 2 shows which check answers each question.", "pointer to the table", "clean"),
    ("The sections below describe the two episodes.", "pointer: roadmap", "clean"),
    ("Table 2 lists all checks; the authors made it from the logs.", "author statement", "clean"),
    # No word list decides these: they are dismissed as the author asked, and a reader judges them.
    ("Every reason attributed to that account is quoted from the records.", "author statement: method", "listed"),
    ("No comparison of build times is attempted here.", "author statement: scope", "listed"),
    ("The package was not run on macOS.", "author statement: runs", "listed"),
    ("It never deletes user files.", "author statement", "listed"),
    ("Every generated file is checked against its recorded hash.", "author statement", "listed"),
    ("The release was tested on Linux.", "author statement", "listed"),
    ("The crate ships a binary for one target only.", "author statement", "listed"),
    # A clear sign of a fact about the world is refused under any label.
    ("The authors read 96 commits.", "author statement", "refused"),
    ("The fix landed in commit 3fa6ac2f0e1b.", "author statement", "refused"),
    ("The article follows the usual advice [4].", "author statement", "refused"),
    ("The lesson is the article's.", "the authors' view", "refused")])
def test_a_dismissal_is_refused_only_on_a_clear_sign_and_otherwise_listed(sentence, reason, outcome):
    """Four runs in a row reworded sentences of the paper to get past a word list (pytest-asyncio, vulture, 2026-12-17)."""
    assert dismissal(sentence, reason) == outcome


@pytest.mark.parametrize("sentence", [
    "What a suite wrote to run all tests and fixtures in one event loop.",
    "A dash means the tool reported nothing; a number is the exit code.",
    '"run" marks cells observed in Section 3.2.'])
def test_a_caption_title_and_its_key_are_dismissed_with_scope_words_in_them(sentence):
    text = ("# A\n\nTable 1. What a suite wrote to run all tests and fixtures in one event loop. A dash means the tool reported "
            'nothing; a number is the exit code. "run" marks cells observed in Section 3.2.\n')
    assert dismissal(sentence, "caption", text) == "clean"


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


LISTED = "It never deletes user files."
DOUBT_PAPER = "# T\n\nWe read the code. " + LISTED + " The tool keeps 3 files.\n"


def doubtful_setup(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    (root / "paper.md").write_text(DOUBT_PAPER, encoding="utf-8")
    (root / "src.txt").write_text("keeps 3 files\n", encoding="utf-8")
    ledger = root / "claims.json"
    ledger.write_text(json.dumps({"manuscript": "paper.md", "claims": [{
        "id": "C1", "claim": "The tool keeps 3 files.", "kind": "observed_static", "manuscript_quote": "The tool keeps 3 files.",
        "sources": [{"path": "src.txt", "quote": "keeps 3 files"}]}],
        "not_factual": [{"sentence": LISTED, "reason": "author statement: our reading"}]}), encoding="utf-8")
    draft = root / "draft.json"
    draft.write_text(json.dumps([{"id": "V1", "claim": "The tool keeps 3 files.", "manuscript_quote": "The tool keeps 3 files."}]),
                     encoding="utf-8")
    return root, ledger, draft


def test_a_doubtful_dismissal_is_reported_sent_to_the_verifier_and_open_in_the_bundle_until_judged(tmp_path):
    root, ledger, draft = doubtful_setup(tmp_path)
    result = workspace.evidence(root, ledger, tmp_path / "evidence")
    assert result["unbound_factual_sentences"] == 0 and result["refused_dismissals"] == 0 and result["doubtful_dismissals"] == 1
    assert "## Dismissals a reader has to judge" in (tmp_path / "evidence/evidence.md").read_text(encoding="utf-8")
    sent = root / "sent.json"
    checked = workspace.check_claims(root / "paper.md", [draft], ledger, output=sent)
    assert checked["verified"] is True and checked["doubtful_dismissals"][0]["sentence"] == LISTED
    entries = json.loads(sent.read_text(encoding="utf-8"))
    judge = entries[-1]
    assert judge["type"] == "dismissal" and judge["manuscript_quote"] == LISTED and judge["id"] == workspace.dismissal_id(LISTED)
    # Once sent, it is not sent again; and it never counts as a checked claim.
    later = root / "later.json"
    later.write_text(json.dumps([{"id": "V2", "claim": "The authors of the article read the code of the tool.",
                                  "manuscript_quote": "We read the code."}]), encoding="utf-8")
    again = root / "sent-2.json"
    workspace.check_claims(root / "paper.md", [later], ledger, [sent], output=again)
    assert [e["id"] for e in json.loads(again.read_text(encoding="utf-8"))] == ["V2"]

    doubtful = {LISTED: "author statement; does not say that it is about the authors' own work"}
    paper, record = [{"source": root / "paper.md", "path": "paper.md"}], root / "v.json"
    rows = [{"source": record, "path": "v.json"}]

    def open_items(verdict):
        record.write_text(json.dumps([{**entries[0], "verdict": "correct"}, {**judge, "verdict": verdict}]), encoding="utf-8")
        return support._verification_findings(rows, paper, {LISTED: "author statement"}, doubtful)["open"]

    record.write_text(json.dumps([{**entries[0], "verdict": "correct"}]), encoding="utf-8")
    unjudged = support._verification_findings(rows, paper, {LISTED: "author statement"}, doubtful)["open"]
    assert len(unjudged) == 1 and unjudged[0].startswith("Dismissal not judged by a verifier")
    assert open_items("correct") == []
    assert any("unresolved" in item for item in open_items("wrong"))


def test_a_changed_context_is_reported_when_the_next_list_is_checked_not_at_bundle_time(tmp_path):
    """pytest-asyncio run: a pass of 27 claims went on this link alone, found only by the bundle."""
    context = "Each run started from a fresh clone with `--frozen-lockfile` set."
    first = tmp_path / "first.json"
    first.write_text(json.dumps([{**SETUP, "sentences": [SETUP["manuscript_quote"]]},
                                 {**RESULT, "context": context, "sentences": [RESULT["manuscript_quote"]]}]), encoding="utf-8")
    paper, new = tmp_path / "p.md", tmp_path / "new.json"
    paper.write_text(PAPER.replace("a fresh clone", "the same clone"), encoding="utf-8")
    changed = "Each run started from the same clone with `--frozen-lockfile` set."
    setup = {**SETUP, "id": "W1", "rechecks": "V1", "claim": SETUP["claim"].replace("a fresh", "the same"), "manuscript_quote": changed}
    new.write_text(json.dumps([setup]), encoding="utf-8")
    report = workspace.check_claims(paper, [new], earlier=[first])
    assert [(row["id"], "context passage is no longer" in row["problems"][0]) for row in report["problems"]] == [("V2", True)]
    new.write_text(json.dumps([setup, {**RESULT, "id": "W2", "rechecks": "V2", "context": changed}]), encoding="utf-8")
    assert workspace.check_claims(paper, [new], earlier=[first])["problems"] == []
    # vulture run: the recheck stands in a list that is itself an earlier one by the last pass.
    second, last = tmp_path / "second.json", tmp_path / "last.json"
    second.write_text(json.dumps([{**e, "sentences": [e["manuscript_quote"]]} for e in json.loads(new.read_text(encoding="utf-8"))]),
                      encoding="utf-8")
    last.write_text(json.dumps([{**setup, "id": "Z1"}]), encoding="utf-8")
    assert workspace.check_claims(paper, [last], earlier=[first, second])["problems"] == []


def test_refusals_are_clear_signs_and_a_summary_that_names_its_claims_is_exempt():
    """neumorphism-ui and vulture runs: dismissals verified before must not be refused by the new check."""
    def state(sentence, reason, ids=("V1",)):
        if workspace._dismissal_problem(sentence, reason, set(ids), sentence):
            return "refused"
        return "listed" if workspace._dismissal_doubt(sentence, reason, set(ids), sentence) else "clean"
    assert state("The sample says nothing about the other 67 items.", "summary: sums up V1") == "clean"
    assert state("The sample says nothing about the other 67 items.", "summary of the section") == "refused"
    assert state("It is taken from each tool's documentation [1]–[4] and from the runs in Section 3.", "pointer to Section 3") == "listed"
    assert state("We ran Vulture on itsdangerous at commit `672971d`.", "author statement: what we ran") == "listed"
    assert state("Vulture changed this in commit `672971d`.", "author statement: what we ran") == "refused"
    assert state("The release was tested on Linux.", "author statement") == "listed"
    assert state("It never deletes user files.", "pointer to the design") == "listed"


def test_a_record_made_before_two_sentences_were_split_still_covers_each(tmp_path):
    """pytest-asyncio run, after the split at `release."[12] A renamed`: its verified records name the joined sentence."""
    first, second = 'The plan says: "Both names will work in this release."[12]', "A renamed method allows that order."
    paper = tmp_path / "paper.md"
    paper.write_text(f"# T\n\n{first} {second}\n", encoding="utf-8")
    quotes = ['"Both names will work in this release."', second]
    assert workspace._unbound(paper.read_text(encoding="utf-8"), quotes, {f"{first} {second}"}) == []
    assert workspace._unbound(paper.read_text(encoding="utf-8"), quotes, {"Another sentence."}) == [first]
    assert workspace.SENTENCE_END.split('He answered: "Did it ever work?" [9]. The same reports followed.') == [
        'He answered: "Did it ever work?" [9].', "The same reports followed."]


def test_a_kept_disagreement_on_an_unchanged_sentence_goes_to_the_human_author(tmp_path):
    paper, record = tmp_path / "paper.md", tmp_path / "v.json"
    paper.write_text(PAPER, encoding="utf-8")
    record.write_text(json.dumps([{**SETUP, "verdict": "correct"}, {**RESULT, "verdict": "correct"},
                                  {**RESULT, "id": "X9", "verdict": "partly", "note": "Four of five is not most.",
                                   "resolution": "kept: the log lists five projects and four passes"}]), encoding="utf-8")
    opened = support._verification_findings([{"source": record, "path": "v.json"}], [{"source": paper, "path": "paper.md"}])["open"]
    assert len(opened) == 1 and "against the correct verdict V2" in opened[0] and "human author decides" in opened[0]


def test_sentences_split_after_a_closing_quote_with_a_citation():
    text = '# T\n\nThe note says "deprecated in this release."[12] A renamed fixture keeps 2 names.\n'
    assert workspace.factual_sentences(text) == ['The note says "deprecated in this release."[12]', "A renamed fixture keeps 2 names."]


def test_words_the_authors_quote_are_not_their_own_belief():
    text = '# T\n\nA maintainer wrote "I think this is fine" in the issue. We believe the fix holds.\n'
    assert workspace.first_person_statements(text) == ["We believe the fix holds."]


@pytest.mark.parametrize("sentence,reason,listed", [
    ("It never deletes user files.", "recommendation", True),
    ("The tool deletes every file in 3 folders.", "recommendation", True),
    ("Pin only the major version.", "recommendation", False),
    ("The safer choice should be every maintainer's default.", "recommendation", False),
    ("The tool fails in 47 of 52 projects.", "summary of C1", True),
    ("It never deletes user files.", "summary of C1", True),
    ("The tool fails in 3 of 10 projects.", "summary of C1", False),
    ("Case M6 in Section 3.2 shows the failure.", "summary of C1", False)])
def test_no_category_lets_a_fact_pass_in_silence(sentence, reason, listed):
    claims = {"C1": "Version 2 failed in 3 of 10 projects."}
    assert workspace._dismissal_problem(sentence, reason, claims, sentence) is None
    assert bool(workspace._dismissal_doubt(sentence, reason, claims, sentence)) is listed
