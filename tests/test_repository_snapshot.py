"""Repository capture uses real Git objects and never executes the captured project."""

from datetime import datetime
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
snapshot = importlib.import_module("_repository_snapshot")
URL = "https://github.com/example/research-software"


def git(root, *arguments, input=None):
    return subprocess.run(
        ["git", "-c", "user.name=Repository fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgSign=false", "-c", f"core.hooksPath={root / 'empty-hooks'}",
         "-c", "core.autocrlf=false",
         # Detached auto-maintenance can repack fixture objects while a test compares bytes.
         "-c", "maintenance.auto=false", "-c", "gc.auto=0", *arguments],
        cwd=root, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    ).stdout


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    (root / "README.md").write_bytes("Actual source — 첫 revision.\r\n".encode("utf-8"))
    (root / "src").mkdir()
    (root / "src/analysis.py").write_bytes(b"from pathlib import Path\nPath('PROJECT_EXECUTED').touch()\n")
    (root / "unused.md").write_bytes(b"Unselected source\n")
    git(root, "add", "README.md", "src/analysis.py", "unused.md")
    git(root, "commit", "--quiet", "-m", "Initial fixture")
    initial = git(root, "rev-parse", "HEAD").decode().strip()
    link = git(root, "hash-object", "-w", "--stdin", input=b"README.md").decode().strip()
    git(root, "update-index", "--add", "--cacheinfo", f"120000,{link},readme-link")
    git(root, "update-index", "--add", "--cacheinfo", f"160000,{initial},vendor/submodule")
    git(root, "commit", "--quiet", "-m", "Special tracked entries")
    git(root, "tag", "capture-v1")
    (root / "README.md").write_bytes(b"Later default-branch revision\n")
    git(root, "add", "README.md")
    git(root, "commit", "--quiet", "-m", "Later default branch")
    return root


@pytest.fixture
def local_clone(repository, monkeypatch):
    run = subprocess.run
    calls = []

    def redirected(command, *arguments, **kwargs):
        calls.append((list(command), kwargs))
        if "clone" in command or "fetch" in command:
            command = list(command)
            # Only replace the remote URL; all capture commands use real Git.
            command[command.index(URL)] = repository.as_uri()
        return run(command, *arguments, **kwargs)

    monkeypatch.setattr(snapshot.subprocess, "run", redirected)
    return calls


def test_capture_retains_selected_original_bytes_and_pinned_provenance(tmp_path, repository, local_clone):
    output = tmp_path / "captured"
    result = snapshot.capture_repository(URL + ".git/", output,
                                         paths=["README.md", "src/analysis.py"], ref="capture-v1")
    report = json.loads((output / "repository.json").read_text(encoding="utf-8"))
    assert report["repository_url"] == URL and report["requested_ref"] == "capture-v1"
    assert report["commit_sha"] == git(repository, "rev-parse", "capture-v1").decode().strip()
    assert report["commit_sha"] != git(repository, "rev-parse", "HEAD").decode().strip()
    assert report["tree_sha"] == git(repository, "rev-parse", "capture-v1^{tree}").decode().strip()
    assert report["git_object_format"] == git(repository, "rev-parse", "--show-object-format").decode().strip()
    assert datetime.fromisoformat(report["commit_timestamp"]).tzinfo is not None
    assert datetime.fromisoformat(report["retrieved_at"]).tzinfo is not None
    assert (report["tracked_entry_count"], report["retained_file_count"], report["unretained_entry_count"]) == (5, 2, 3)
    assert result["commit_sha"] == report["commit_sha"]
    for source in report["sources"]:
        original = git(repository, "show", "capture-v1:" + source["repository_path"])
        assert (output / source["path"]).read_bytes() == original
        assert source["sha256"] == hashlib.sha256(original).hexdigest()
        assert source["bytes"] == len(original)
        assert source["git_blob_sha"] == git(repository, "rev-parse", "capture-v1:" + source["repository_path"]).decode().strip()
        assert source["git_blob_sha"] != source["sha256"]
        assert source["commit_pinned_url"] == URL + "/blob/" + report["commit_sha"] + "/" + source["repository_path"]
    assert not (output / "sources/unused.md").exists()
    assert not (repository / "PROJECT_EXECUTED").exists()
    assert not report["project_code_executed"]
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert {entry["path"] for entry in manifest["files"]} == {"repository.json", "sources/README.md", "sources/src/analysis.py"}
    for entry in manifest["files"]:
        assert entry["sha256"] == hashlib.sha256((output / entry["path"]).read_bytes()).hexdigest()
    clone, options = next((command, options) for command, options in local_clone if "clone" in command)
    assert {"--depth=1", "--no-checkout", "--no-recurse-submodules", "--branch=capture-v1"} <= set(clone)
    assert Path(clone[0]).is_absolute()
    assert options["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert options["env"]["GCM_INTERACTIVE"] == "Never"
    assert not any("checkout" in command or "submodule" in command for command, _ in local_clone)


@pytest.mark.parametrize("ref", [None, "main"])
def test_default_and_named_branch_refs_capture_the_branch(tmp_path, repository, local_clone, ref):
    result = snapshot.capture_repository(URL, tmp_path / "default", paths=["README.md"], ref=ref)
    assert result["requested_ref"] == ref
    assert result["commit_sha"] == git(repository, "rev-parse", "HEAD").decode().strip()
    assert (tmp_path / "default/sources/README.md").read_bytes() == b"Later default-branch revision\n"


@pytest.mark.parametrize("uppercase", [False, True])
def test_full_commit_sha_captures_an_unadvertised_past_commit(tmp_path, repository, local_clone, uppercase):
    commit = git(repository, "rev-parse", "HEAD~2").decode().strip()
    ref = commit.upper() if uppercase else commit
    output = tmp_path / "past-commit"
    result = snapshot.capture_repository(URL, output, paths=["README.md", "src/analysis.py"], ref=ref)
    assert result["requested_ref"] == ref
    assert result["commit_sha"] == commit
    assert result["tree_sha"] == git(repository, "rev-parse", commit + "^{tree}").decode().strip()
    assert result["git_object_format"] == "sha1"
    assert (result["tracked_entry_count"], result["retained_file_count"], result["unretained_entry_count"]) == (3, 2, 1)
    for source in result["sources"]:
        original = git(repository, "show", commit + ":" + source["repository_path"])
        assert (output / source["path"]).read_bytes() == original
        assert source["git_blob_sha"] == git(repository, "rev-parse", commit + ":" + source["repository_path"]).decode().strip()
        assert source["sha256"] == hashlib.sha256(original).hexdigest()
        assert source["bytes"] == len(original)
        assert source["commit_pinned_url"] == URL + "/blob/" + commit + "/" + source["repository_path"]
    assert not result["project_code_executed"]
    assert not (repository / "PROJECT_EXECUTED").exists()
    fetch, = [command for command, _ in local_clone if "fetch" in command]
    assert {"--depth=1", "--no-tags", "--no-recurse-submodules"} <= set(fetch)
    assert fetch[-2:] == [URL, commit]
    assert not any("clone" in command or "checkout" in command or "submodule" in command for command, _ in local_clone)


def test_full_sha_must_resolve_to_the_requested_commit(tmp_path, repository, local_clone):
    git(repository, "tag", "-a", "annotated", "-m", "Annotated tag")
    tag_object = git(repository, "rev-parse", "annotated").decode().strip()
    output = tmp_path / "tag-object"
    with pytest.raises(ValueError, match="resolved to a different commit"):
        snapshot.capture_repository(URL, output, paths=["README.md"], ref=tag_object)
    assert not output.exists()
    assert not any("ls-tree" in command for command, _ in local_clone)


def test_unavailable_commit_sha_fails_without_fallback_or_output(tmp_path, local_clone):
    output = tmp_path / "missing-commit"
    with pytest.raises(ValueError, match="Git fetch failed"):
        snapshot.capture_repository(URL, output, paths=["README.md"], ref="0" * 40)
    assert not output.exists()
    assert len([command for command, _ in local_clone if "fetch" in command]) == 1
    assert not any("clone" in command for command, _ in local_clone)


@pytest.mark.parametrize("ref", [None, "capture-v1"])
@pytest.mark.parametrize("context", ["git_dir", "repository_paths"])
def test_capture_isolates_repository_paths_and_preserves_transport_environment(tmp_path, repository, local_clone, monkeypatch, ref, context):
    commit = git(repository, "rev-parse", ref or "HEAD").decode().strip()
    expected = git(repository, "show", commit + ":README.md")
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    git(unrelated, "init", "--quiet", "--initial-branch=main")
    (unrelated / "keep.txt").write_bytes(b"Unrelated repository content\n")
    git(unrelated, "add", "keep.txt")
    git(unrelated, "commit", "--quiet", "-m", "Unrelated fixture")
    before = {path.relative_to(unrelated).as_posix(): path.read_bytes()
              for path in unrelated.rglob("*") if path.is_file()}
    inherited = {
        "GIT_DIR": str(unrelated / ".git"),
        "GIT_COMMON_DIR": str(unrelated / ".git"),
        "GIT_WORK_TREE": str(unrelated),
        "GIT_IMPLICIT_WORK_TREE": "0",
        "GIT_INDEX_FILE": str(unrelated / ".git/index"),
        "GIT_OBJECT_DIRECTORY": str(unrelated / ".git/objects"),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(unrelated / ".git/objects"),
        "GIT_GRAFT_FILE": str(unrelated / ".git/info/grafts"),
        "GIT_SHALLOW_FILE": str(unrelated / ".git/shallow"),
        "GIT_PREFIX": "caller/subdirectory/",
        "GIT_NAMESPACE": "caller",
    }
    if context == "git_dir":
        inherited = {"GIT_DIR": inherited["GIT_DIR"]}
    transport = {
        "GIT_ASKPASS": str(tmp_path / "configured-askpass"),
        "HTTPS_PROXY": "http://proxy.invalid:8080",
        "GIT_SSL_CAINFO": str(tmp_path / "configured-ca.pem"),
        "GIT_CONFIG_PARAMETERS": "'http.userAgent'='think-tank-test'",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.extraHeader",
        "GIT_CONFIG_VALUE_0": "X-Think-Tank-Test: retained",
    }
    # Restoring an inherited empty GIT_CONFIG_VALUE_0 with putenv deletes it on Windows.
    monkeypatch.setattr(os, "environ", {**os.environ, **inherited, **transport})
    parent_environment = dict(os.environ)

    result = snapshot.capture_repository(URL, tmp_path / "captured", paths=["README.md"], ref=ref)

    after = {path.relative_to(unrelated).as_posix(): path.read_bytes()
             for path in unrelated.rglob("*") if path.is_file()}
    assert after == before
    assert dict(os.environ) == parent_environment
    assert result["requested_ref"] == ref and result["commit_sha"] == commit
    assert (tmp_path / "captured/sources/README.md").read_bytes() == expected
    for _, options in local_clone:
        if "env" in options:
            assert not inherited.keys() & options["env"].keys()
            assert {name: options["env"][name] for name in transport} == transport


def test_existing_output_is_preserved_before_git_is_called(tmp_path, monkeypatch):
    output = tmp_path / "existing"
    output.mkdir()
    (output / "keep.txt").write_bytes(b"Original output")
    monkeypatch.setattr(snapshot.subprocess, "run", lambda *a, **k: pytest.fail("Existing output must fail before Git"))
    with pytest.raises(FileExistsError):
        snapshot.capture_repository(URL, output, paths=["README.md"])
    assert list(output.iterdir()) == [output / "keep.txt"]
    assert (output / "keep.txt").read_bytes() == b"Original output"


@pytest.mark.parametrize("path, message", [
    ("missing.py", "missing"),
    ("readme-link", "symlink"),
    ("vendor/submodule/source.py", "submodule"),
])
def test_missing_or_nonregular_selection_leaves_no_output(tmp_path, local_clone, path, message):
    output = tmp_path / "invalid-selection"
    with pytest.raises(ValueError, match=message):
        snapshot.capture_repository(URL, output, paths=[path])
    assert not output.exists()


@pytest.mark.parametrize("url", [
    "http://github.com/example/project",
    "https://token@github.com/example/project",
    "https://github.com.evil.invalid/example/project",
    "ssh://git@github.com/example/project",
    "https://github.com/example/project/tree/main",
    "https://github.com/example/project?token=secret",
])
def test_invalid_repository_urls_fail_before_git(tmp_path, monkeypatch, url):
    monkeypatch.setattr(snapshot.subprocess, "run", lambda *a, **k: pytest.fail("Invalid URL must fail before Git"))
    with pytest.raises(ValueError):
        snapshot.capture_repository(url, tmp_path / "invalid-url", paths=["README.md"])
    assert not (tmp_path / "invalid-url").exists()


@pytest.mark.parametrize("paths", [[], ["../outside"], ["src\\outside"], ["README.md", "readme.md"]])
def test_unsafe_or_ambiguous_selection_fails_before_git(tmp_path, monkeypatch, paths):
    monkeypatch.setattr(snapshot.subprocess, "run", lambda *a, **k: pytest.fail("Invalid selection must fail before Git"))
    with pytest.raises(ValueError):
        snapshot.capture_repository(URL, tmp_path / "invalid-path", paths=paths)
    assert not (tmp_path / "invalid-path").exists()


def test_all_tracked_files_are_captured_and_links_are_listed_as_skipped(tmp_path, repository, local_clone):
    output = tmp_path / "everything"
    report = snapshot.capture_repository(URL, output, everything=True)
    assert [row["repository_path"] for row in report["sources"]] == ["README.md", "src/analysis.py", "unused.md"]
    assert sorted(report["skipped_paths"]) == ["readme-link", "vendor/submodule"]
    assert (output / "sources/unused.md").read_bytes() == b"Unselected source\n"
    with pytest.raises(ValueError, match="not both"):
        snapshot.capture_repository(URL, tmp_path / "both", paths=["README.md"], everything=True)
