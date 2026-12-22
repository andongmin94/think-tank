"""Select Git for repository captures. Only explicit bootstrap may install it."""

from http.client import HTTPException
from io import BytesIO
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import zipfile

from _publication_files import digest_file, ensure_unlinked


ROOT = Path(__file__).absolute().parents[1]
GIT = Path("cmd/git.exe" if os.name == "nt" else "bin/git")
# The Git builds GitHub Desktop ships, with their SHA-256. These files are not part of the API and its hourly limit.
# They can be older than the latest release, so they are read only when the API gives no answer.
LISTS = {"git-for-windows/git": "https://raw.githubusercontent.com/desktop/dugite-native/main/dependencies.json",
         "desktop/dugite-native": "https://raw.githubusercontent.com/desktop/dugite/main/script/embedded-git.json"}


class _Unavailable(OSError):
    """A server gave no file. A damaged or unexpected answer is a ValueError and never permits a second source."""


def _release(system, machine):
    if system == "win32":
        return "git-for-windows/git", r"MinGit-\d+\.\d+\.\d+(?:\.\d+)?-64-bit\.zip"
    arch = {"x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine.lower())
    os_name = {"darwin": "macOS", "linux": "ubuntu"}.get(system)
    if not arch or not os_name:
        raise ValueError("이 플랫폼에서는 Git을 별도로 준비하세요.")
    return "desktop/dugite-native", rf"dugite-native-v\d+\.\d+\.\d+-[0-9a-f]+-{os_name}-{arch}\.tar\.gz"


def _asset(release, repository, pattern):
    if (not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False
            or not re.fullmatch(r"v\d+\.\d+\.\d+(?:\.windows\.\d+|-\d+)?", str(release.get("tag_name")))
            or not isinstance(release.get("assets"), list)):
        raise ValueError("Git의 최신 안정판 정보를 확인할 수 없습니다.")
    candidates = [item for item in release["assets"] if isinstance(item, dict)
                  and re.fullmatch(pattern, str(item.get("name")))]
    if len(candidates) != 1:
        raise ValueError("이 플랫폼용 휴대용 Git 배포 파일을 식별할 수 없습니다.")
    item = candidates[0]
    url = f"https://github.com/{repository}/releases/download/{release['tag_name']}/{item['name']}"
    digest = str(item.get("digest"))
    if item.get("browser_download_url") != url or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Git 배포 파일의 공식 URL 또는 SHA-256을 확인할 수 없습니다.")
    return url, digest.removeprefix("sha256:")


def _listed(data, repository):
    """Read a list as a release, so that `_asset` checks it like an API response."""
    try:
        files = data["git"]["files"] if repository == "git-for-windows/git" else list(data.values())
        tag = files[0]["url"].removeprefix(f"https://github.com/{repository}/releases/download/").split("/")[0]
        assets = [{"name": item["filename" if "filename" in item else "name"], "browser_download_url": item["url"],
                   "digest": f"sha256:{item['checksum']}"} for item in files]
    except (AttributeError, IndexError, KeyError, TypeError) as exc:
        raise ValueError("Git 배포 목록을 읽을 수 없습니다.") from exc
    return {"draft": False, "prerelease": False, "tag_name": tag, "assets": assets}


def _refusal(host, error):
    """Tell a request limit, another refusal, a proxy, a certificate and a lost connection apart."""
    direct = " 기다리지 않으려면 https://git-scm.com/downloads 에서 Git을 직접 설치한 뒤 다시 실행하세요."
    if isinstance(error, HTTPError):
        headers, code = error.headers, error.code
        try:
            body = error.read(65536).decode("utf-8", "replace").lower()
        except (OSError, HTTPException):
            body = ""
        if code == 429 or code == 403 and (headers.get("x-ratelimit-remaining") == "0" or headers.get("retry-after")
                                           or "rate limit" in body):
            wait = headers.get("retry-after") or ""
            reset = headers.get("x-ratelimit-reset") or ""
            seconds = int(wait) if wait.isdecimal() else int(reset) - time.time() if reset.isdecimal() else 0
            # GitHub counts per hour. Another result means that a clock is wrong.
            when = f"약 {math.ceil(seconds / 60)}분" if 0 < seconds <= 3660 else "한 시간쯤"
            return (f"{host}의 요청 횟수 제한에 걸렸습니다. 인터넷 주소를 함께 쓰는 회사나 학교에서는 다른 사람의 요청도 합산됩니다. "
                    f"{when} 뒤에 다시 실행하세요.{direct}")
        if code >= 500:
            return f"{host} 서버에 문제가 있습니다. 잠시 뒤에 다시 실행하세요. (HTTP {code}){direct}"
        return f"{host}에서 요청을 거부했습니다. 회사나 학교의 인터넷 차단을 확인하세요. (HTTP {code}){direct}"
    reason = getattr(error, "reason", error)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"{host}의 보안 인증서를 확인하지 못했습니다. PC의 날짜와 시간, 회사나 학교의 보안 프로그램을 확인하세요. ({reason}){direct}"
    if "Tunnel connection failed" in str(reason):
        return f"프록시가 {host} 접속을 거부했습니다. 프록시 설정을 확인하세요. ({reason}){direct}"
    return f"{host}에 연결하지 못했거나 연결이 끊겼습니다. 인터넷 연결을 확인한 뒤 다시 실행하세요. ({reason})"


def _open(url):
    try:
        response = urlopen(Request(url, headers={"User-Agent": "Think-Tank-bootstrap"}), timeout=90)
    except (URLError, OSError, HTTPException) as exc:
        raise _Unavailable(_refusal(urlsplit(url).netloc, exc)) from exc
    location = urlsplit(response.geturl())
    hosts = ("raw.githubusercontent.com",) if url in LISTS.values() else (
        "api.github.com", "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")
    if location.scheme != "https" or location.netloc not in hosts:
        response.close()
        raise ValueError("Git 다운로드 주소가 GitHub HTTPS 주소가 아닙니다.")
    return response


def _save(url, output):
    """Copy a whole response. A connection that ends early is not a damaged file."""
    with _open(url) as response:
        try:
            shutil.copyfileobj(response, output)
        except (OSError, HTTPException) as exc:
            raise _Unavailable(_refusal(urlsplit(url).netloc, exc)) from exc
        if getattr(response, "length", None):
            raise _Unavailable(_refusal(urlsplit(url).netloc, OSError("파일을 끝까지 받지 못했습니다.")))


def _json(url):
    data = BytesIO()
    _save(url, data)
    return json.loads(data.getvalue())


def _find(repository, pattern):
    """Only a failed request permits the second source. A wrong name, address or checksum stops the installation."""
    try:
        release = _json(f"https://api.github.com/repos/{repository}/releases/latest")
    except _Unavailable as first:
        print("GitHub API gave no answer. Reading the Git list maintained by GitHub Desktop", file=sys.stderr)
        try:
            release = _listed(_json(LISTS[repository]), repository)
        except _Unavailable as second:
            raise _Unavailable(f"{first} 예비 목록도 받지 못했습니다. {second}") from first
    return _asset(release, repository, pattern)


def _extract(archive, folder):
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as package:
            for entry in package.infolist():
                name = entry.orig_filename
                if (name.startswith("/") or "\\" in name or ":" in name or ".." in PurePosixPath(name).parts
                        or stat.S_ISLNK(entry.external_attr >> 16)):
                    raise ValueError("안전하지 않은 MinGit ZIP 항목입니다.")
            package.extractall(folder)
    else:
        # The HTTPS helper is a relative link to git-remote-http inside the distribution.
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(folder, filter="data")


def _portable(folder, env):
    git = folder / GIT
    ensure_unlinked(git)
    if os.name == "nt":
        helpers = folder / "ucrt64/bin"
        https = helpers / "git-remote-https.exe"
    else:
        helpers = folder / "libexec/git-core"
        https = helpers / "git-remote-https"
        env["GIT_TEMPLATE_DIR"] = str(folder / "share/git-core/templates")
        if sys.platform == "linux":
            env["PREFIX"] = str(folder)
            cert = folder / "ssl/cacert.pem"
            ensure_unlinked(cert)
            if cert.is_file():
                env.setdefault("GIT_SSL_CAINFO", str(cert))
    ensure_unlinked(helpers)
    if (not git.is_file() or not os.access(git, os.X_OK) or not https.is_file()
            or not https.resolve().is_relative_to(folder.resolve())):
        raise ValueError(f"휴대용 Git 또는 HTTPS 도구가 올바르지 않습니다. 기존 폴더를 확인하세요. {folder}")
    env["GIT_EXEC_PATH"] = str(helpers)
    env["PATH"] = os.pathsep.join(filter(None, (str(git.parent), env.get("PATH"))))
    return git


def _probe(git, env):
    result = subprocess.run([git, "--version"], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=True)
    if not result.stdout.startswith(b"git version "):
        raise ValueError("Git 실행 파일의 버전을 확인할 수 없습니다.")


def _install(folder):
    if os.getenv("UV_OFFLINE", "").lower() in {"1", "true", "yes", "on"}:
        raise ValueError("Git이 없고 UV_OFFLINE 설정으로 다운로드할 수 없습니다.")
    repository, pattern = _release(sys.platform, platform.machine())
    print(f"Downloading the latest stable Git from {repository} to {folder}", file=sys.stderr)
    url, digest = _find(repository, pattern)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".git-bin-") as tmp:
        archive, stage = Path(tmp) / url.rsplit("/", 1)[1], Path(tmp) / "git"
        with archive.open("xb") as output:
            _save(url, output)
        if digest_file(archive) != digest:
            raise ValueError("Git 배포 파일의 SHA-256이 일치하지 않습니다.")
        stage.mkdir()
        try:
            _extract(archive, stage)
        except (tarfile.TarError, zipfile.BadZipFile) as exc:
            raise ValueError(f"Git 배포 파일을 안전하게 풀 수 없습니다. {exc}") from exc
        env = os.environ.copy()
        _probe(_portable(stage, env), env)
        ensure_unlinked(folder)
        if folder.exists():
            raise ValueError(f"기존 Git 폴더를 덮어쓸 수 없습니다. {folder}")
        stage.rename(folder)


def git_executable(env, *, install=False):
    """Return an absolute executable and configure only its child's environment."""
    env.pop("GIT_EXEC_PATH", None)
    found = shutil.which(GIT.name)
    # Do not launch Apple's installation prompt when /usr/bin/git is just a stub.
    if found and sys.platform == "darwin" and Path(found).resolve() == Path("/usr/bin/git"):
        if subprocess.run(["/usr/bin/xcode-select", "-p"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            found = None
    if found and Path(found).is_absolute():
        git = Path(found)
        if git.parent.parent.name == ".git-bin":
            git = _portable(git.parent.parent, env)
    else:
        folder = ROOT / ".git-bin"
        ensure_unlinked(folder)
        if not folder.exists():
            if not install:
                raise ValueError("Git을 찾지 못했습니다. scripts/bootstrap.ps1 또는 sh scripts/bootstrap.sh를 실행하세요.")
            _install(folder)
        git = _portable(folder, env)
    if install:
        _probe(git, env)
    return str(git)
