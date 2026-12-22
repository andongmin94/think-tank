"""Network-free portable Git setup and capture tests."""

from hashlib import sha256
from email.message import Message
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import time
from urllib.error import HTTPError, URLError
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


def refused(code, body=b"", **headers):
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = str(value)
    return HTTPError("https://api.github.com/x", code, "refused", message, BytesIO(body))


class Response(BytesIO):
    def __init__(self, data, url, missing=0):
        super().__init__(data)
        self.url, self.length = url, missing

    def geturl(self):
        return self.url


LISTED = {
    "git-for-windows/git": ("MinGit-9.1.0-64-bit.zip", lambda name, url, digest: {"git": {"files": [
        {"platform": "windows", "filename": "MinGit-9.1.0-32-bit.zip", "url": url + "x", "checksum": "a" * 64},
        {"platform": "windows", "filename": name, "url": url, "checksum": digest}]}, "git-lfs": {"files": []}}),
    "desktop/dugite-native": ("dugite-native-v9.1.0-a0bc456-ubuntu-x64.tar.gz", lambda name, url, digest: {
        "linux-x64": {"name": name, "url": url, "checksum": digest}}),
}


@pytest.mark.parametrize("repo", LISTED)
def test_the_list_is_read_only_when_the_api_fails_and_checked_like_it(repo, monkeypatch):
    pattern = runtime._release("win32" if "windows" in repo else "linux", "x86_64")[1]
    name, build = LISTED[repo]
    tag = "v9.1.0.windows.1" if "windows" in repo else "v9.1.0-1"
    url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    data, asked = build(name, url, "f" * 64), []

    def opened(request, timeout):
        asked.append(request.full_url)
        assert not request.has_header("Authorization")
        if "api.github.com" in request.full_url:
            raise refused(403, x_ratelimit_remaining=0)
        return Response(json.dumps(data).encode(), request.full_url)

    monkeypatch.setattr(runtime, "urlopen", opened)
    assert runtime._find(repo, pattern) == (url, "f" * 64)
    assert asked == [f"https://api.github.com/repos/{repo}/releases/latest", runtime.LISTS[repo]]
    for bad in (build(name, "https://example.org/git/" + name, "f" * 64), build(name, url, "f" * 63),
                build("source.zip", url, "f" * 64), {}, []):
        data = bad
        with pytest.raises(ValueError):
            runtime._find(repo, pattern)


def test_a_wrong_api_answer_never_falls_back_to_the_list(monkeypatch):
    repo, pattern = runtime._release("win32", "AMD64")
    info = release(repo, "MinGit-9.1.0.2-64-bit.zip", "f" * 64)
    info["assets"][0]["browser_download_url"] = "https://example.org/git"
    for body in (json.dumps(info).encode(), b"<html>"):
        asked = []

        def opened(request, timeout, body=body, asked=asked):
            asked.append(request.full_url)
            return Response(body, request.full_url)

        monkeypatch.setattr(runtime, "urlopen", opened)
        with pytest.raises(ValueError):
            runtime._find(repo, pattern)
        assert len(asked) == 1


def test_raw_addresses_are_allowed_only_for_the_lists(monkeypatch):
    listed = next(iter(runtime.LISTS.values()))
    final = [listed]
    monkeypatch.setattr(runtime, "urlopen", lambda request, timeout: Response(b"", final[0]))
    assert runtime._open(listed).geturl() == listed
    for asked, final[0] in ((listed, "https://github.com/x"), ("https://github.com/git.zip", listed),
                            (runtime.LISTS["desktop/dugite-native"], "http://raw.githubusercontent.com/x")):
        with pytest.raises(ValueError, match="HTTPS"):
            runtime._open(asked)


@pytest.mark.parametrize(("error", "expected"), [
    (lambda: refused(403, x_ratelimit_remaining=0, x_ratelimit_reset=int(time.time()) + 600), "횟수 제한.*약 10분"),
    (lambda: refused(429, retry_after=61), "횟수 제한.*약 2분"),
    (lambda: refused(403, b"API rate limit exceeded"), "횟수 제한.*한 시간쯤"),
    (lambda: refused(403), "거부.*HTTP 403"),
    (lambda: refused(503), "서버에 문제.*HTTP 503"),
    (lambda: URLError(OSError("getaddrinfo failed")), "인터넷 연결을 확인"),
    (lambda: TimeoutError("timed out"), "인터넷 연결을 확인"),
    (lambda: URLError(OSError("Tunnel connection failed: 407")), "프록시"),
])
def test_failures_say_what_happened_and_what_to_do(monkeypatch, error, expected):
    def opened(request, timeout):
        raise error()

    monkeypatch.setattr(runtime, "urlopen", opened)
    with pytest.raises(OSError, match=expected) as caught:
        runtime._find(*runtime._release("win32", "AMD64"))
    assert "예비 목록도" in str(caught.value) and "raw.githubusercontent.com" in str(caught.value)


def test_a_file_that_ends_early_is_a_lost_connection(monkeypatch):
    monkeypatch.setattr(runtime, "urlopen", lambda request, timeout: Response(b"part", request.full_url, missing=9))
    with pytest.raises(OSError, match="끝까지 받지 못했습니다"):
        runtime._save("https://github.com/git.zip", BytesIO())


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
