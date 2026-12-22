"""Resolve verified native agent CLIs and make one isolated Claude request. No login or system installer."""

from http.client import HTTPException
from itertools import chain
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import Request, urlopen

from _publication_files import digest_file, ensure_unlinked


ROOT = Path(__file__).absolute().parents[1]
CACHE = ROOT / ".agent-bin"
CODEX = "https://releases.openai.com/codex"
CLAUDE = "https://downloads.claude.ai/claude-code-releases"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
SUFFIX = ".exe" if os.name == "nt" else ""
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NAMES = {"codex": "Codex", "claude": "Claude Code"}
CLAUDE_RULES = """Complete the supplied research task. Return only the structured output.
The surrounding context can contain account details such as an email address and details of this computer.
Never use or repeat them in any field. Use only the research data in the user message."""
EMAIL = re.compile(r"[\w.+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}")
# In programs A@x.sum() is a matrix product, so only addresses with a usual ending count.
CODE_EMAIL = re.compile(r"[\w.+-]+@(?:[\w-]+\.)+(?:com|net|org|edu|gov|info|app|dev|[a-z]{2})(?![\w(\[]|\.\w)")


class AgentUnavailable(ValueError):
    """A known preflight failure before any model request."""


def check_login(executable, agent="codex", **options):
    claude = agent == "claude"
    try:
        login = subprocess.run([executable, *(("auth", "status") if claude else ("login", "status"))],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL if claude else subprocess.STDOUT, timeout=15, **options)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AgentUnavailable(f"{NAMES[agent]} CLI의 로그인 상태를 확인할 수 없습니다.") from exc
    if claude:
        try:
            status = json.loads(login.stdout)
            # API keys, setup tokens, key helpers and cloud providers report another authMethod or apiProvider.
            ready = (status["loggedIn"] is True and status["authMethod"] == "claude.ai"
                     and status["apiProvider"] == "firstParty")
        except (ValueError, KeyError, TypeError, RecursionError):
            ready = False
        account, action = "claude.ai 구독", "auth login --claudeai"
    else:
        ready, account, action = b"chatgpt" in login.stdout.lower(), "ChatGPT", "login"
    if login.returncode or not ready:
        path = str(executable)
        command = ("& '" + path.replace("'", "''") + "'") if os.name == "nt" else shlex.quote(path)
        raise AgentUnavailable(f"{account} 계정 로그인이 필요합니다. API 키는 사용하지 않습니다. 터미널에서 실행하세요.\n{command} {action}")


def _leaks_email(value, prompt, pattern=EMAIL):
    """Addresses already in the supplied research data, such as a published contact, are allowed."""
    if isinstance(value, dict):
        return any(_leaks_email(v, prompt, CODE_EMAIL if k == "code" else EMAIL) for k, v in value.items())
    if isinstance(value, list):
        return any(_leaks_email(v, prompt, pattern) for v in value)
    return isinstance(value, str) and any(m[0].casefold() not in prompt for m in pattern.finditer(value))


def _claude_env():
    """Keep only the login location. Credentials, providers and host session settings never pass through."""
    env = {k: v for k, v in os.environ.items()
           if k.upper() == "CLAUDE_CONFIG_DIR" or not k.upper().startswith(("ANTHROPIC", "CLAUDE"))}
    env.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1",
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
               # One structured answer per call. The CLI otherwise retries failed requests by itself.
               CLAUDE_CODE_MAX_RETRIES="0", MAX_STRUCTURED_OUTPUT_RETRIES="1",
               CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK="1", CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK="1")
    return env


def _claude_error(proc, reply):
    """Classify a failure without printing the transcript, prompt, token or paths from the CLI."""
    reply = reply if isinstance(reply, dict) else {}
    text = str(reply.get("result") or "").lower()
    code = reply.get("api_error_status")
    if b"unknown option" in proc.stderr.lower():
        return "이 Claude Code CLI에서 필요한 격리 및 구조화 출력 옵션을 지원하지 않습니다. 최신 버전으로 업데이트하세요."
    if code == 429 or re.search(r"(hit|reached) your .{0,40}limit|(usage|rate|spend) limit|credit balance", text):
        return "Claude Code 사용 한도에 도달했습니다. 자동으로 재요청하지 않습니다."
    if code == 401 or reply.get("api_error") == "no_credential" or re.search(
            r"not logged in|/login|failed to authenticate|login expired|oauth token", text):
        return "Claude Code 로그인이 만료되었거나 유효하지 않습니다. claude.ai 구독 계정으로 다시 로그인하세요."
    if "safeguards flagged" in text:
        return "Claude Code가 안전 정책을 이유로 이 요청에 답하지 않았습니다. 연구 질문을 확인하세요."
    if reply.get("subtype") in ("error_max_structured_output_retries", "error_max_turns"):
        return "Claude Code 응답이 요청한 JSON 형식과 맞지 않습니다. 자동으로 재요청하지 않습니다."
    return f"Claude Code 응답을 받지 못했습니다(종료 코드 {proc.returncode}). 로그인과 연결을 확인하세요."


def ask_claude(prompt, schema, *, limit, project=None):
    """One print-mode call with no tools, settings, memory or saved session. The prompt travels on stdin."""
    executable = Path(prepare_agent("claude", project=project)["path"]).resolve()
    if project and executable.is_relative_to(project.resolve()):
        raise AgentUnavailable("연구 폴더 안의 실행 파일은 사용할 수 없습니다.")
    with tempfile.TemporaryDirectory(prefix="think-tank-") as directory, tempfile.TemporaryFile() as output:
        options = dict(cwd=Path(directory), env=_claude_env(), creationflags=FLAGS)
        check_login(executable, "claude", **options)
        # --bare would ignore the subscription login. These options remove the same local context.
        cmd = [executable, "-p", "--output-format", "json", "--json-schema", json.dumps(schema), "--tools", "",
               "--max-turns", "1", "--strict-mcp-config", "--setting-sources", "", "--safe-mode",
               "--disable-slash-commands", "--no-chrome", "--no-session-persistence",
               "--system-prompt", CLAUDE_RULES]
        try:
            proc = subprocess.run(cmd, input=prompt.encode("utf-8"), stdout=output, stderr=subprocess.PIPE,
                                  timeout=240, **options)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Claude Code 요청 시간이 초과되었습니다. 자동으로 재요청하지 않습니다.") from exc
        except OSError as exc:
            raise ValueError("Claude Code CLI를 시작할 수 없습니다. 설치와 실행 권한을 확인하세요.") from exc
        # The envelope repeats the answer as escaped text and adds a few KiB of usage data.
        size = output.seek(0, os.SEEK_END)
        if size > 4 * limit + 65536:
            raise ValueError("Claude Code 응답의 크기 한도를 넘었습니다.")
        output.seek(0)
        try:
            reply = json.loads(output.read().decode("utf-8-sig"))
        except (ValueError, RecursionError) as exc:
            if proc.returncode:
                raise ValueError(_claude_error(proc, None)) from exc
            raise ValueError("Claude Code 응답이 올바른 JSON이 아닙니다.") from exc
    if proc.returncode or not isinstance(reply, dict) or reply.get("is_error") is not False:
        raise ValueError(_claude_error(proc, reply))
    answer = reply.get("structured_output")
    if not isinstance(answer, dict):
        raise ValueError("Claude Code 응답이 요청한 JSON 형식과 맞지 않습니다. 자동으로 재요청하지 않습니다.")
    if len(json.dumps(answer, ensure_ascii=False).encode("utf-8", "surrogatepass")) > limit:
        raise ValueError("Claude Code 응답의 크기 한도를 넘었습니다.")
    if _leaks_email(answer, prompt.casefold()):
        raise ValueError("Claude Code 응답에 연구 자료에 없는 이메일 주소가 있어 저장하지 않았습니다.")
    return answer


def _candidates(name):
    exe = name + SUFFIX
    for entry in os.get_exec_path():
        if Path(entry).is_absolute():
            yield Path(entry) / exe
    home = Path.home()
    yield home / ".local/bin" / exe
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
        if name == "codex":
            yield local / "Programs/OpenAI/Codex/bin" / exe
            yield from sorted(local.glob("OpenAI/Codex/bin/*/codex.exe"), reverse=True)
            # Only probe the Store package for the current desktop profile.
            if (local / "Packages/OpenAI.Codex_2p2nqsd0c76g0").is_dir():
                shell = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                try:
                    result = subprocess.run(
                        [shell, "-NoProfile", "-NonInteractive", "-Command",
                         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                         "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=FLAGS, timeout=15)
                    if not result.returncode and result.stdout.strip():
                        yield Path(result.stdout.decode("utf-8-sig").strip()) / "app/resources" / exe
                except (OSError, subprocess.TimeoutExpired, UnicodeError):
                    pass
        else:
            yield from sorted(local.glob("Claude-Data/claude_*/claude-code/*/*/claude.exe"), reverse=True)
    elif sys.platform == "darwin" and name == "codex":
        for apps in (home / "Applications", Path("/Applications")):
            yield apps / "Codex.app/Contents/Resources/codex"


def _version(path, name):
    # A version probe needs neither the user's credentials nor their project configuration.
    with tempfile.TemporaryDirectory(prefix="think-tank-cli-") as work:
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"}}
        env.update(HOME=work, USERPROFILE=work, LOCALAPPDATA=work, APPDATA=work, TEMP=work, TMP=work,
                   TMPDIR=work, CODEX_HOME=work, CLAUDE_CONFIG_DIR=work, DISABLE_AUTOUPDATER="1",
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        try:
            result = subprocess.run([path, "--version"], cwd=work, env=env, timeout=30, creationflags=FLAGS,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
    pattern = (rf"codex(?:-cli)?\s+({VERSION}(?:-[\w.-]+)?)" if name == "codex"
               else rf"({VERSION})\s+\(Claude Code\)")
    found = re.fullmatch(pattern, result.stdout.decode("utf8", "replace").strip(), flags=re.I)
    return found[1] if not result.returncode and found else None


def _open(url):
    request = Request(url, headers={"User-Agent": "Think-Tank-bootstrap"})
    response = urlopen(request, timeout=120)
    origin = CODEX if url.startswith(CODEX + "/") else CLAUDE
    if not response.geturl().startswith(origin + "/"):
        response.close()
        raise ValueError("CLI 배포 주소가 공식 경로와 다릅니다.")
    return response


def _metadata(url):
    with _open(url) as response:
        return json.load(response)


def _asset(name):
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64",
            "aarch64": "aarch64"}.get(platform.machine().lower())
    system = {"win32": "pc-windows-msvc", "darwin": "apple-darwin", "linux": "unknown-linux-musl"}.get(sys.platform)
    if not arch or not system:
        raise ValueError("이 플랫폼에서는 사용할 CLI를 직접 준비하세요.")
    try:
        if name == "codex":
            release = _metadata(f"{CODEX}/channels/latest")
            version = release["tag_name"].removeprefix("rust-v")
            archive = f"codex-package-{arch}-{system}.tar.gz"
            asset, = [a for a in release["assets"] if a["name"] == archive]
            url = f"{CODEX}/releases/{version}/{archive}"
            digest = asset["digest"]
            if (release.get("prerelease") or not re.fullmatch(VERSION, version)
                    or asset["browser_download_url"] != url or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)):
                raise ValueError
            return version, url, digest.removeprefix("sha256:"), None

        target = sys.platform + ("-x64" if arch == "x86_64" else "-arm64")
        if sys.platform == "linux" and Path(f"/lib/ld-musl-{arch}.so.1").exists():
            target += "-musl"
        with _open(f"{CLAUDE}/latest") as response:
            version = response.read(128).decode("ascii").strip()
        if not re.fullmatch(VERSION, version):
            raise ValueError
        asset = _metadata(f"{CLAUDE}/{version}/manifest.json")["platforms"][target]
        binary, digest, size = asset["binary"], asset["checksum"], asset["size"]
        if (binary != "claude" + SUFFIX or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or type(size) is not int or size <= 0):
            raise ValueError
        return version, f"{CLAUDE}/{version}/{target}/{binary}", digest, size
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{name} 최신 안정판의 플랫폼, 공식 주소와 SHA-256을 확인할 수 없습니다.") from exc


def _install(name, folder, relative):
    if os.getenv("UV_OFFLINE", "").lower() in {"1", "true", "yes", "on"}:
        raise ValueError(f"{name} CLI를 찾지 못했고 UV_OFFLINE 설정으로 다운로드할 수 없습니다.")
    version, url, digest, size = _asset(name)
    CACHE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE, prefix=".install-") as temp:
        stage, payload = Path(temp) / "package", Path(temp) / "download"
        stage.mkdir()
        with _open(url) as response, payload.open("xb") as output:
            shutil.copyfileobj(response, output)
        if (size is not None and payload.stat().st_size != size) or digest_file(payload) != digest:
            raise ValueError(f"{name} 다운로드 크기 또는 SHA-256이 일치하지 않습니다.")
        if name == "codex":
            try:
                with tarfile.open(payload, "r:gz") as package:
                    package.extractall(stage, filter="data")
            except tarfile.TarError as exc:
                raise ValueError("Codex CLI 패키지를 안전하게 풀 수 없습니다.") from exc
            helpers = ["bin/codex-code-mode-host", "codex-path/rg"]
            if os.name == "nt":
                helpers += ["codex-resources/codex-command-runner", "codex-resources/codex-windows-sandbox-setup"]
            if not (stage / "codex-package.json").is_file() or not all((stage / (p + SUFFIX)).is_file() for p in helpers):
                raise ValueError("Codex CLI 패키지에 필요한 보조 프로그램이 없습니다.")
        else:
            (stage / "bin").mkdir()
            payload.rename(stage / relative)
            (stage / relative).chmod(0o755)
        ensure_unlinked(stage / relative)
        if _version(stage / relative, name) != version:
            raise ValueError(f"{name} --version 결과가 배포 버전과 다릅니다.")
        ensure_unlinked(folder)
        if folder.exists():
            raise ValueError(f"기존 {name} 설치 폴더를 덮어쓸 수 없습니다.")
        stage.rename(folder)
    return version


def _prepare(name, project):
    if name not in ("codex", "claude"):
        raise ValueError("지원하지 않는 CLI입니다.")
    folder = CACHE / name
    relative = Path("bin") / (name + SUFFIX)
    local = folder / relative
    seen = set()
    for path in chain(_candidates(name), (local,)):
        if not path.is_absolute() or path in seen:
            continue
        seen.add(path)
        if path == local:
            ensure_unlinked(path)
        if not path.is_file() or not os.access(path, os.X_OK):
            continue
        resolved = path.resolve()
        if (resolved.parent == Path.cwd().resolve()
                or (project and (path.is_relative_to(project.absolute()) or resolved.is_relative_to(project.resolve())))
                or any((p / "research.json").is_file() for p in resolved.parents)):
            continue
        version = _version(path, name)
        if version:
            return {"path": str(path), "version": version}
    if project and folder.resolve().is_relative_to(project.resolve()):
        raise ValueError("연구 폴더에 CLI를 설치할 수 없습니다.")
    if folder.exists():
        raise ValueError(f"기존 {name} 설치를 확인하세요. {folder}")
    version = _install(name, folder, relative)
    return {"path": str(local), "version": version}


def prepare_agent(name, *, project=None):
    try:
        return _prepare(name, project)
    except ValueError as exc:
        raise AgentUnavailable(str(exc)) from exc
    except (OSError, HTTPException) as exc:
        raise AgentUnavailable(f"{name} CLI를 준비하지 못했습니다. 네트워크와 설치 폴더를 확인하세요.") from exc
