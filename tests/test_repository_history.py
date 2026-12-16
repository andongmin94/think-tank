"""History capture writes citable commit cards from real Git history."""

import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
snapshot = importlib.import_module("_repository_snapshot")
history = importlib.import_module("_repository_history")
workspace = importlib.import_module("research_workspace")
URL = "https://github.com/example/history-fixture"


def git(root, *arguments):
    return subprocess.run(
        ["git", "-c", "user.name=History fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgSign=false", "-c", "core.autocrlf=false", "-c", "maintenance.auto=false",
         "-c", "gc.auto=0", *arguments],
        cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    (root / "journal.ts").write_text("a\nb\nc\n", encoding="utf-8")
    git(root, "add", "journal.ts")
    git(root, "commit", "--quiet", "-m", "feat: first journal")
    (root / "src").mkdir()
    git(root, "mv", "journal.ts", "src/journal.ts")
    (root / "src/journal.ts").write_text("a\nb\nc\nd\n", encoding="utf-8")
    (root / "package-lock.json").write_text("{}\n" * 50, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "fix: 범위 없는 override 수정\n\nBody line.\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
    (root / "src/journal.ts").write_text("a\nb\nc\nd\n\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "chore: formatting, behaviour unchanged")
    return root


@pytest.fixture
def redirected(repository, monkeypatch):
    run = subprocess.run

    def replace(command, *arguments, **kwargs):
        command = list(command)
        if URL in command:
            command[command.index(URL)] = repository.as_uri()
        return run(command, *arguments, **kwargs)
    monkeypatch.setattr(snapshot.subprocess, "run", replace)


def test_history_writes_commit_cards_path_line_counts_and_trailer_counts(tmp_path, redirected):
    output = tmp_path / "history"
    result = history.capture_history(URL, output, follow=["src/journal.ts"])
    assert result["commit_count"] == 3 and result["non_english_messages"] == 1 and result["co_author_commits"] == 1
    report = json.loads((output / "history.json").read_text(encoding="utf-8"))
    assert report["co_author_trailers"]["by_name"] == {"Claude Opus 5.5 <noreply@anthropic.com>": 1}
    assert report["co_author_trailers"]["per_followed_path"] == {"src/journal.ts": {"commits": 3, "with_co_author": 1}}
    cards = {path.read_text(encoding="utf-8").split("\n", 1)[0]: path.read_text(encoding="utf-8")
             for path in (output / "commits").iterdir()}
    korean = next(card for card in cards.values() if "범위 없는" in card)
    assert "message-language non-English" in korean
    assert "fix: 범위 없는 override 수정\n\nBody line.\n\nCo-Authored-By:" in korean
    # Lockfiles are listed but excluded from the size total.
    assert "package-lock.json\t(generated/lockfile, excluded from total)" in korean
    # Numstat lists a rename as a deletion and an addition (no rename detection).
    assert "total excluding generated/lockfiles: +4 -3 net +1" in korean
    lines = next((output / "paths").iterdir()).read_text(encoding="utf-8").splitlines()
    assert [line.split()[2] for line in lines[1:4]] == ["5", "4", "3"]
    assert lines[3].endswith("journal.ts | feat: first journal") and lines[-1].startswith("first commit in this history: ")
    assert (output / "manifest.json").is_file()


def test_history_refuses_existing_output_before_git(tmp_path, monkeypatch):
    output = tmp_path / "existing"
    output.mkdir()
    monkeypatch.setattr(snapshot.subprocess, "run", lambda *a, **k: pytest.fail("must not call Git"))
    with pytest.raises(FileExistsError):
        history.capture_history(URL, output)


def test_factual_sentences_without_a_claim_are_reported():
    text = ("# Title\n\nThe tool runs. Commit abc1234 removed the lock. It has `src/journal.ts` and 20 tests.\n\n"
            "| Tool | Behaviour |\n| --- | --- |\n| Bun | One parent level |\n| dpkg | Keeps `conffiles` 2 ways |\n\n"
            "```ts\nconst x = 1\n```\n\n## References\n\n[1] Something 2026.\n")
    found = workspace.factual_sentences(text)
    assert found == ["Commit abc1234 removed the lock.", "It has `src/journal.ts` and 20 tests.",
                     "| dpkg | Keeps `conffiles` 2 ways |"]
    assert workspace._unbound(text, ["Commit abc1234 removed the lock"]) == found[1:]


@pytest.mark.parametrize("sentence,listed", [
    ("The first version was the most elaborate.", True),  # the d677bb8 error: no digit, hash or path
    ("None of the ingredients is new.", True),
    ("Some tools respect the deletion [2], [3].", True),
    ("Then `clean` removes it.", True),
    ("Copier refuses to start.", True),  # named in mid-sentence elsewhere
    ("First, the developer reruns the tool.", False),
    ("Letters stand for file contents.", False)])
def test_facts_without_a_digit_hash_or_path_are_listed(sentence, listed):
    text = f"# T\n\nWe compare it with Copier and others.\n\n{sentence}\n"
    assert (sentence in workspace.factual_sentences(text)) is listed


def test_a_fragment_quote_does_not_cover_its_sentence():
    sentence = "Third, an assistant wrote part of it: 15 commits name a co-author, the same model that wrote this article."
    assert workspace._unbound(sentence, ["15 commits name a co-author"]) == [sentence]
    assert workspace._unbound(sentence, ["an assistant wrote part of it", "15 commits name a co-author",
                                         "the same model that wrote this article"]) == []
    # Most words quoted, but the number left out still needs its own claim.
    counted = "The lock file was removed from the module in that commit, which left 537 lines."
    assert workspace._unbound(counted, ["The lock file was removed from the module in that commit"]) == [counted]


def test_a_dismissed_sentence_needs_a_reason_and_reopens_when_edited(tmp_path):
    paper, ledger = tmp_path / "paper.md", tmp_path / "claims.json"
    paper.write_text("The tool keeps 3 files. Figure 1 shows the order.\n", encoding="utf-8")
    value = {"manuscript": "paper.md",
             "claims": [{"id": "C1", "kind": sorted(workspace.KINDS)[0], "claim": "c",
                         "manuscript_quote": "The tool keeps 3 files", "sources": []}],
             "not_factual": [{"sentence": "Figure 1 shows the order.", "reason": "pointer to the figure"}]}
    ledger.write_text(json.dumps(value), encoding="utf-8")
    assert workspace.evidence(tmp_path, ledger, tmp_path / "e1")["unbound_factual_sentences"] == 0
    assert "pointer to the figure" in (tmp_path / "e1/evidence.md").read_text(encoding="utf-8")
    paper.write_text("The tool keeps 3 files. Figure 1 shows the 2 orders.\n", encoding="utf-8")
    assert workspace.evidence(tmp_path, ledger, tmp_path / "e2")["unbound_factual_sentences"] == 1
    value["not_factual"][0]["reason"] = ""
    ledger.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="reason"):
        workspace.evidence(tmp_path, ledger, tmp_path / "e3")


@pytest.mark.parametrize("sentence,reason,refused", [
    ("So the check is not new.", "conclusion from two paragraphs", True),  # the a824e93 draft
    ("Renaming should help, because the target then holds either content.", "recommendation", True),
    ("Use a rename, as the package does [12].", "recommendation", True),
    ("Compare every file before restoring any.", "recommendation", False),
    ("The tool keeps all files.", "pointer to nothing", True),
    ("Table 2 shows all results.", "pointer to a table", False),
    ("Is any journal needed at all?", "question", False),
    ("The check does not close every gap.", "summary", True),
    ("The check does not close every gap.", "summary of C1", False),
    ("We read all four versions.", "author statement: scope", False),
    ("No listening test, measurement, or interview was carried out.", "author statement", False),
    ("Claude Opus 5.5 (Anthropic), a generative AI model, drafted all sections.", "author statement: AI use", False),
    ("It never deletes user files.", "author statement: our reading", True),
    ("We read all 83 tracked files and 96 commits.", "author statement: scope", True),  # the mix-live draft
    ("The user inserts a plug-in that adds 64 more.", "example: premise", False),
    ("Every run writes 2 logs.", "example: invented", True),
    ("The user calls `undo()` first.", "example: premise", True)])
def test_a_dismissal_needs_a_category_that_fits_the_sentence(sentence, reason, refused):
    text = ("# A\n\nConsider a worked example. The user inserts a plug-in\nthat adds 64 more. The user calls `undo()` first.\n\n"
            "# B\n\nEvery run writes 2 logs.\n")
    assert (workspace._dismissal_problem(sentence, reason, {"C1"}, text) is not None) is refused


@pytest.mark.parametrize("sentence,reason,refused", [
    ("What the second run did to each edit, by version.", "caption title", False),
    ("Table 2: Evidence in Aider and dpkg.", "caption title", False),
    ("How tools that edit projects treat later changes.", "caption title", False),
    ("Gray marks content written by the tool.", "caption key", False),
    ("All four journals also store a hash.", "caption", True),
    ("Version v2 also stores a hash.", "caption", True),
    ("Gray shows that v4 keeps the edit.", "caption key", True),
    ("The last column gives 35 conditions.", "caption key", True),
    ("Figure 1 shows how v4 works.", "caption", True),
    ("Anthropic also makes Claude Code, one of the tools in Table 2.", "author statement: interest", False),
    ("Frontron names Claude as a coauthor.", "author statement: interest", True),
    ("Anthropic makes Claude Code.", "author statement: interest", True)])
def test_captions_and_disclosures_can_be_dismissed_as_written(sentence, reason, refused):
    """The d1ce41c draft bent such sentences out of shape to get past the check."""
    text = ("## Runs\n\nAnthropic makes Claude Code.\n\nTable 1. What the second run did to each edit,\nby version. "
            "All four journals also store a hash. Version v2 also stores a hash. Gray marks content written by the tool. "
            "Gray shows that v4 keeps the edit. The last column gives 35 conditions.\n\nFigure 1 shows how v4 works.\n\n"
            "Table 2: Evidence in Aider and dpkg.\n\n**Table 3.** How tools that edit projects treat later changes.\n\n## Acknowledgments\n\n"
            "Anthropic also makes Claude Code, one of the tools in Table 2. Frontron names Claude as a coauthor.\n")
    assert (workspace._dismissal_problem(sentence, reason, set(), text) is not None) is refused


def test_a_failed_claim_check_leaves_no_list_to_send(tmp_path):
    paper, draft, ledger, send = (tmp_path / n for n in ("p.md", "draft.json", "ledger.json", "send.json"))
    paper.write_text("Every run ends.\n", encoding="utf-8")
    source = {"path": "a", "start_line": 1, "end_line": 1, "quote": "q"}
    ledger.write_text(json.dumps({"claims": [{"id": "C1", "manuscript_quote": "Every run ends.", "sources": [source]}]}), encoding="utf-8")
    command = ["check-claims", "--manuscript", str(paper), "--claims", str(draft), "--ledger", str(ledger), "--output", str(send)]
    entry = {"id": "V1", "claim": "It ends.", "manuscript_quote": "Every run ends.", "where": "a"}
    draft.write_text(json.dumps([entry]), encoding="utf-8")
    assert workspace.main(command) == 1 and not send.exists()
    entry["claim"] = "Every Frontron run ends."
    draft.write_text(json.dumps([entry]), encoding="utf-8")
    assert workspace.main(command) == 0 and json.loads(send.read_text(encoding="utf-8")) == [entry]
    assert workspace.main(command) == 2  # A list that was sent is never replaced.


def test_a_quote_covers_one_sentence_and_survives_hard_wrapping(tmp_path):
    text = "The tool has 3 commands, e.g. Undo.\nIt never deletes\nuser files.\n\n| A | 1 |\n| B | 2 |\n"
    sentences = ["The tool has 3 commands, e.g. Undo.", "It never deletes user files.", "| A | 1 |", "| B | 2 |"]
    assert workspace.factual_sentences(text) == sentences
    assert workspace._unbound(text, ["The tool has 3 commands, e.g. Undo.", "It never deletes\nuser files.", "| A | 1 |"]) == ["| B | 2 |"]
    assert workspace._unbound(text, [text.split("\n\n")[0], "| A | 1 |\n| B | 2 |"]) == sentences
    paper, claims, ledger = tmp_path / "p.md", tmp_path / "c.json", tmp_path / "l.json"
    paper.write_text("It never deletes\nuser files. Every run ends.\n", encoding="utf-8")
    quotes = ["It never deletes user files.", "Every run ends."]
    source = {"path": "a.py", "start_line": 1, "end_line": 1, "quote": "a"}

    def check(quotes, sources):
        claims.write_text(json.dumps([{"id": f"V{i}", "claim": "Frontron works.", "manuscript_quote": q}
                                      for i, q in enumerate(quotes)]), encoding="utf-8")
        ledger.write_text(json.dumps({"claims": [{"id": f"C{i}", "manuscript_quote": q, "sources": sources}
                                                 for i, q in enumerate(quotes)]}), encoding="utf-8")
        return workspace.check_claims(paper, [claims], ledger)
    assert check(quotes, [source])["verified"] is True
    assert check(quotes, ["todo"])["sentences_without_ledger_source"] == quotes
    report = check([" ".join(quotes)], [source])
    assert "several sentences" in report["problems"][0]["problems"][0] and report["uncovered_sentences"] == quotes


def test_refused_dismissals_stay_open_and_plain_sentences_are_listed(tmp_path):
    paper, ledger = tmp_path / "paper.md", tmp_path / "claims.json"
    paper.write_text("The tool keeps 3 files. So every check is old. Those locks protect the tool against other copies.\n",
                     encoding="utf-8")
    ledger.write_text(json.dumps({"manuscript": "paper.md", "claims": [
        {"id": "C1", "kind": sorted(workspace.KINDS)[0], "claim": "c", "manuscript_quote": "The tool keeps 3 files", "sources": []}],
        "not_factual": [{"sentence": "So every check is old.", "reason": "conclusion"}]}), encoding="utf-8")
    workspace.evidence(tmp_path, ledger, tmp_path / "e")
    report = json.loads((tmp_path / "e/evidence.json").read_text(encoding="utf-8"))
    assert report["unbound_factual_sentences"] == ["So every check is old."] and report["not_factual"] == []
    assert "start the reason with" in report["refused_dismissals"][0]["problem"]
    assert report["plain_sentences"] == ["Those locks protect the tool against other copies."]


def test_claims_are_checked_before_a_verifier_sees_them(tmp_path):
    paper, claims = tmp_path / "paper.md", tmp_path / "claims.json"
    paper.write_text("The tool keeps 3 files. It also deletes 2 logs. Every run ends.\n", encoding="utf-8")
    rows = [{"id": "V1", "claim": "It also deletes 2 logs.", "manuscript_quote": "It also deletes 2 logs."},
            {"id": "V2", "claim": "Frontron keeps 3 files; accept it.", "manuscript_quote": "The tool keeps 3 files."},
            {"id": "V3", "claim": "word " * 36, "manuscript_quote": "never written"}]
    claims.write_text(json.dumps(rows), encoding="utf-8")
    report = workspace.check_claims(paper, [claims])
    found = {row["id"]: " / ".join(row["problems"]) for row in report["problems"]}
    assert "does not see" in found["V1"] and "accept or assume" in found["V2"]
    assert "not in the manuscript" in found["V3"] and "over 35 words" in found["V3"]
    assert report["uncovered_sentences"] == ["Every run ends."] and report["verified"] is False
    good = tmp_path / "good.json"
    good.write_text(json.dumps([{"id": "V4", "claim": "Every Frontron run ends.", "manuscript_quote": "Every run ends."}]),
                    encoding="utf-8")
    report = workspace.check_claims(paper, [good], earlier=[claims])
    assert report["verified"] is True

    # The mix-live run filled the ledger only after verification; now the check needs it first.
    ledger = tmp_path / "ledger.json"
    source = {"path": "a", "start_line": 1, "end_line": 1, "quote": "q"}
    sourced = [{"id": "C1", "manuscript_quote": "The tool keeps 3 files.", "sources": [source]},
               {"id": "C3", "manuscript_quote": "It also deletes 2 logs.", "sources": [source]},
               {"id": "C2", "manuscript_quote": "Every run ends.", "sources": []}]
    ledger.write_text(json.dumps({"claims": sourced}), encoding="utf-8")
    report = workspace.check_claims(paper, [good], ledger, earlier=[claims])
    assert report["sentences_without_ledger_source"] == ["Every run ends."] and report["verified"] is False
    command = ["check-claims", "--manuscript", str(paper), "--claims", str(good), "--earlier", str(claims), "--ledger", str(ledger)]
    assert workspace.main(command) == 1
    sourced[2]["sources"] = [source]
    ledger.write_text(json.dumps({"claims": sourced}), encoding="utf-8")
    assert workspace.main(command) == 0


def test_table_headers_and_keywords_state_no_fact():
    text = ("Keywords: JUCE 9; every tool\n\n| Question | JUCE 9.0.7 graph |\n| --- | --- |\n| Delay | Restarts 2 lines |\n\n"
            "**Keywords:** 3 things\n\nKeywords matter in all 3 tools.\n")
    assert workspace.factual_sentences(text) == ["| Delay | Restarts 2 lines |", "Keywords matter in all 3 tools."]


def test_follow_can_be_repeated(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(history, "capture_history", lambda url, out, **options: seen.update(options) or {})
    workspace.main(["history", "--url", URL, "--follow", "a.rs", "b.rs", "--follow", "c.rs", "--output-dir", str(tmp_path / "h")])
    assert seen["follow"] == ["a.rs", "b.rs", "c.rs"]
