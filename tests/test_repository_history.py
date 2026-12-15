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
