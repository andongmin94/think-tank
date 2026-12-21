"""Network-free portable Git setup and capture tests."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _git_runtime as runtime


@pytest.fixture
def no_git(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("UV_OFFLINE", raising=False)
    monkeypatch.setattr(runtime, "_open", lambda url: pytest.fail(f"Unexpected network request to {url}"))
    return tmp_path / ".git-bin"


def release(repo, name, digest):
    tag = "v9.1.0.windows.2" if repo == "git-for-windows/git" else "v9.1.0-1"
    url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    return {"draft": False, "prerelease": False, "tag_name": tag, "assets": [
        {"name": name, "browser_download_url": url, "digest": "sha256:" + digest}]}


@pytest.mark.parametrize(("system", "machine", "name"), [
    ("win32", "AMD64", "MinGit-9.1.0.2-64-bit.zip"),
    ("linux", "x86_64", "dugite-native-v9.1.0-a0bc456-ubuntu-x64.tar.gz"),
    ("darwin", "arm64", "dugite-native-v9.1.0-a0bc456-macOS-arm64.tar.gz")])
def test_only_the_official_stable_platform_asset_is_accepted(system, machine, name):
    repo, pattern = runtime._release(system, machine)
    data = release(repo, name, "f" * 64)
    asset = data["assets"][0]
    assert runtime._asset(data, repo, pattern) == (asset["browser_download_url"], "f" * 64)
    for change in ({"name": "source.zip"}, {"digest": None}, {"browser_download_url": "https://example.org/git"}):
        with pytest.raises(ValueError):
            runtime._asset({**data, "assets": [{**asset, **change}]}, repo, pattern)
    with pytest.raises(ValueError):
        runtime._asset({**data, "prerelease": True}, repo, pattern)


def test_absence_offline_and_conflicts_never_start_installs(no_git, monkeypatch):
    with pytest.raises(ValueError, match="bootstrap"):
        runtime.git_executable({})
    monkeypatch.setenv("UV_OFFLINE", "1")
    with pytest.raises(ValueError, match="UV_OFFLINE"):
        runtime.git_executable({}, install=True)
    assert not no_git.exists()
    monkeypatch.delenv("UV_OFFLINE")
    no_git.mkdir()
    (no_git / "mine").write_bytes(b"keep")
    with pytest.raises(ValueError, match="Git"):
        runtime.git_executable({}, install=True)
    assert (no_git / "mine").read_bytes() == b"keep"
    public = no_git.parent / "tools" / runtime.GIT.name
    public.parent.mkdir()
    public.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(public.parent))
    assert runtime.git_executable({}) == str(public)


@pytest.mark.parametrize(("interrupted", "error"), [(False, ValueError), (True, OSError)])
def test_digest_mismatch_and_interrupted_download_leave_no_executable(no_git, monkeypatch, interrupted, error):
    info = release("git-for-windows/git", "MinGit-9.1.0.2-64-bit.zip", "0" * 64)
    windows = runtime._release("win32", "AMD64")
    monkeypatch.setattr(runtime, "_release", lambda *args: windows)

    def download(url):
        if url.endswith("releases/latest"):
            return BytesIO(json.dumps(info).encode())
        if interrupted:
            raise OSError("interrupted")
        return BytesIO(b"tampered")

    monkeypatch.setattr(runtime, "_open", download)
    with pytest.raises(error, match="SHA-256|interrupted"):
        runtime.git_executable({}, install=True)
    assert not list(no_git.parent.iterdir())


def add_file(package, name, target=None):
    item = tarfile.TarInfo(name)
    item.mode = 0o755
    if target:
        item.type, item.linkname = tarfile.SYMTYPE, target
    package.addfile(item)


def test_archive_cannot_write_outside_staging(tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    archive = tmp_path / "file.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("../escape", b"bad")
    with pytest.raises(ValueError):
        runtime._extract(archive, stage)
    archive = tmp_path / "file.tar.gz"
    with tarfile.open(archive, "w:gz") as package:
        add_file(package, "bin/git", "../../escape")
    with pytest.raises(tarfile.TarError):
        runtime._extract(archive, stage)
    assert not (tmp_path / "escape").exists()


def test_private_git_from_setup_and_app_path_reuses_verified_helpers(no_git, monkeypatch):
    archive = BytesIO()
    if os.name == "nt":
        name = "MinGit-9.1.0.2-64-bit.zip"
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("cmd/git.exe", b"git")
            package.writestr("ucrt64/bin/git-remote-https.exe", b"helper")
    else:
        target = "macOS" if sys.platform == "darwin" else "ubuntu"
        name = f"dugite-native-v9.1.0-a0bc456-{target}-x64.tar.gz"
        with tarfile.open(fileobj=archive, mode="w:gz") as package:
            add_file(package, "bin/git")
            add_file(package, "ssl/cacert.pem")
            add_file(package, "libexec/git-core/git-remote-http")
            add_file(package, "libexec/git-core/git-remote-https", "git-remote-http")

    monkeypatch.setattr(runtime.platform, "machine", lambda: "x86_64")
    info = release(runtime._release(sys.platform, "x86_64")[0], name, sha256(archive.getvalue()).hexdigest())
    downloads = [BytesIO(json.dumps(info).encode()), BytesIO(archive.getvalue())]
    monkeypatch.setattr(runtime, "_open", lambda url: downloads.pop(0))
    probes = []
    monkeypatch.setattr(runtime, "_probe", lambda git, env: probes.append(git))
    exe = no_git / runtime.GIT
    assert runtime.git_executable({}, install=True) == str(exe)
    assert not downloads and probes[-1] == exe
    monkeypatch.setenv("UV_OFFLINE", "1")
    for path in ("", str(exe.parent)):
        monkeypatch.setenv("PATH", path)
        env = {"PATH": path, "GIT_EXEC_PATH": "unrelated"}
        assert runtime.git_executable(env, install=True) == str(exe)
        assert Path(env["GIT_EXEC_PATH"]).is_relative_to(no_git)
        assert os.environ["PATH"] == path
        if sys.platform == "linux":
            assert env["PREFIX"] == str(no_git)
            assert env["GIT_SSL_CAINFO"] == str(no_git / "ssl/cacert.pem")
    if os.name != "nt":
        helper = no_git / "libexec/git-core/git-remote-https"
        assert helper.is_symlink()
        helper.unlink()
        helper.symlink_to("/bin/sh")
        with pytest.raises(ValueError, match="HTTPS"):
            runtime.git_executable({})
