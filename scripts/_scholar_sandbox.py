"""Run one experiment in a fresh Windows AppContainer with no network capabilities."""

from contextlib import ExitStack
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

from _publication_files import ensure_unlinked


ROOT = Path(__file__).absolute().parents[1]
VERSION = "3.15"
PREFERRED = "3.15.3"
COMPATIBLE = "3.12.16"
TIMEOUT = 600
MEMORY = 12 * 1024**3
TRAINING_MEMORY = 64 * 1024**3


def max_seconds(device, budget):
    if budget is None:
        return TIMEOUT
    if device != "cuda":
        raise ValueError("장시간 학습 옵션은 CUDA Python에서만 사용할 수 있습니다.")
    if not isinstance(budget, dict) or set(budget) != {"hours", "gpu_memory_percent", "gpu_ids"}:
        raise ValueError("장시간 학습 설정이 올바르지 않습니다.")
    hours, percent, ids = budget["hours"], budget["gpu_memory_percent"], budget["gpu_ids"]
    if type(hours) is not int or not 1 <= hours <= 168:
        raise ValueError("--training-hours는 1~168 사이의 정수로 지정하세요.")
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("--gpu-memory-percent는 1~100 사이의 정수로 지정하세요.")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 32
            or any(type(i) is not int or not 0 <= i <= 31 for i in ids) or len(ids) != len(set(ids))):
        raise ValueError("--gpu-ids는 0~31 사이의 중복 없는 장치 ID를 쉼표로 구분하세요.")
    return hours * 3600


class Unavailable(ValueError):
    """The requested project interpreter or dependencies are absent, before any experiment starts."""


def series(version):
    return ".".join(version.split(".")[:2])


def replay_version(requested, recorded):
    if not isinstance(recorded, str) or not re.fullmatch(r"3\.1[1-5](?:\.\d+)?", recorded):
        raise ValueError("기록된 실험용 Python 버전을 확인하세요.")
    if requested and requested not in (series(recorded), recorded):
        raise ValueError(f"기존 실험과 같은 Python {recorded} 환경이 필요합니다.")
    return recorded


def require_windows():
    if os.name != "nt" or c.sizeof(c.c_void_p) != 8:
        raise ValueError("격리 Python 실험에는 64비트 Windows와 64비트 Python이 필요합니다.")


def windows_versions(requested=None):
    """Use real stable patch directories. uv's minor-version alias may itself be a junction."""
    require_windows()
    root = ROOT / ".uv-python"
    ensure_unlinked(root)
    versions = []
    for folder in root.glob("cpython-3.15.*-windows-x86_64-none"):
        match = re.fullmatch(r"cpython-(3\.15\.\d+)-windows-x86_64-none", folder.name)
        if match:
            versions.append(match[1])
    versions.sort(key=lambda v: (v == PREFERRED, int(v.split(".")[-1])), reverse=True)
    versions.append(COMPATIBLE)
    return [v for v in versions if requested in (None, series(v), v)]


def interpreter(version):
    require_windows()
    if version != COMPATIBLE and not re.fullmatch(r"3\.15\.\d+", version):
        raise ValueError("지원되지 않는 실험용 Python 버전입니다.")
    python = ROOT / ".uv-python" / f"cpython-{version}-windows-x86_64-none" / "python.exe"
    ensure_unlinked(python)
    if not python.is_file():
        raise Unavailable(f"프로젝트 전용 Python {version}이 없습니다.")
    return python


def venv_settings(env):
    config = env / "pyvenv.cfg"
    ensure_unlinked(config)
    if not config.is_file():
        return {}
    return dict(line.split(" = ", 1) for line in config.read_text(encoding="utf8").splitlines() if " = " in line)


def _matches_home(python, home):
    if not home or not Path(home).is_absolute():
        return False
    target = Path(home).resolve()
    if target == python.parent.resolve():
        return True
    # uv retargets its 3.15 junction on patch upgrades. Both workers launch the
    # exact recorded base Python with -S and only reuse the project's cp315 packages.
    root = ROOT / ".uv-python"
    return (Path(home) == root / "cpython-3.15-windows-x86_64-none"
            and python.parent.name.startswith("cpython-3.15.")
            and target.parent == root.resolve()
            and re.fullmatch(r"cpython-3\.15\.\d+-windows-x86_64-none", target.name) is not None
            and (target / "python.exe").is_file())


def environment(python, *, create=False):
    """Select only a venv based on this project's managed Python."""
    version = python.parent.name.split("-")[1]
    minor = series(version)
    available = []
    # Both common names can be occupied by environments pinned to older patches.
    for name in (".venv", f".venv-{minor}", f".venv-{version}"):
        env = ROOT / name
        settings = venv_settings(env)
        if not env.exists():
            available.append(env)
            continue
        if (settings.get("include-system-site-packages") == "false"
                and _matches_home(python, settings.get("home"))):
            executable = env / "Scripts" / "python.exe"
            ensure_unlinked(executable)
            ensure_unlinked(env / "Lib" / "site-packages")
            if executable.is_file():
                return env
    if create and available:
        return available[0]
    raise Unavailable(f"Python {version} 전용 .venv, .venv-{minor}, .venv-{version}를 확인하세요. "
                      "기존 환경은 변경하지 않습니다.")


# Only Windows x64. Use the Win32 types, so imports and pure validation also work off Windows.
P, SIZE = c.c_void_p, c.c_size_t
D, H, W = w.DWORD, w.HANDLE, w.LPCWSTR


class _Capability(c.Structure):
    _fields_ = [("sid", P), ("flags", D)]


class _Security(c.Structure):
    _fields_ = [("sid", P), ("capabilities", P), ("count", D), ("reserved", D)]


class _Startup(c.Structure):
    _fields_ = [("cb", D), ("reserved", P), ("desktop", P), ("title", P),
                ("settings", D * 8), ("show", w.WORD), ("reserved_size", w.WORD), ("reserved2", P), ("stdin", H), ("stdout", H), ("stderr", H),
                ("attributes", P)]


class _Process(c.Structure):
    _fields_ = [("process", H), ("thread", H), ("pid", D), ("tid", D)]


class _Limits(c.Structure):
    _fields_ = [("time", c.c_int64 * 2), ("flags", D), ("minws", SIZE), ("maxws", SIZE),
                ("active", D), ("affinity", SIZE), ("priority", D), ("schedule", D),
                ("counters", c.c_uint64 * 6), ("process_memory", SIZE), ("job_memory", SIZE),
                ("peak_process", SIZE), ("peak_job", SIZE)]


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def _ok(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def _acl(path, sid, permission):
    tool = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
    result = subprocess.run([str(tool), str(path), "/grant:r", f"*{sid}:(OI)(CI){permission}", "/Q"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=0x08000000)
    if result.returncode:
        raise ValueError("실험 전용 폴더 권한을 설정하지 못했습니다.")


def _sid_text(stack, kernel, advapi, sid):
    text = w.LPWSTR()
    _ok(_api(advapi, "ConvertSidToStringSidW", w.BOOL, P, P)(sid, c.byref(text)))
    stack.callback(_api(kernel, "LocalFree", P, P), text)
    return text.value


def _read_capability(stack, kernel):
    # A local, installation-specific name. It grants no network or system capabilities.
    name = "ThinkTankRuntime" + hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:32]
    derive = _api(c.WinDLL("kernelbase", use_last_error=True), "DeriveCapabilitySidsFromName",
                  w.BOOL, W, P, P, P, P)
    groups, apps = c.POINTER(P)(), c.POINTER(P)()
    ng, na = D(), D()
    _ok(derive(name, c.byref(groups), c.byref(ng), c.byref(apps), c.byref(na)))
    free = _api(kernel, "LocalFree", P, P)
    for array, count in ((groups, ng.value), (apps, na.value)):
        stack.callback(free, array)
        for i in range(count):
            stack.callback(free, array[i])
    if na.value != 1:
        raise ValueError("실험 환경의 읽기 권한을 구성할 수 없습니다.")
    return apps[0]


def allow_runtime_read(python):
    """One grant on the dedicated interpreter and packages, only during explicit setup."""
    kernel = c.WinDLL("kernel32", use_last_error=True)
    advapi = c.WinDLL("advapi32", use_last_error=True)
    with ExitStack() as stack:
        sid = _sid_text(stack, kernel, advapi, _read_capability(stack, kernel))
        for root in (python.parent, environment(python) / "Lib" / "site-packages"):
            _acl(root, sid, "RX")


def _profile(stack, kernel, advapi):
    env = c.WinDLL("userenv", use_last_error=True)
    name = "ThinkTank.Experiment." + uuid.uuid4().hex
    sid = P()
    create = _api(env, "CreateAppContainerProfile", c.c_long, W, W, W, P, D, P)
    error = create(name, name, name, None, 0, c.byref(sid))
    if error:
        raise c.WinError(error & 0xffff)
    stack.callback(_api(env, "DeleteAppContainerProfile", c.c_long, W), name)
    stack.callback(_api(advapi, "FreeSid", P, P), sid)
    return sid, _sid_text(stack, kernel, advapi, sid)


def _job(stack, kernel, memory):
    job = _ok(_api(kernel, "CreateJobObjectW", H, P, W)(None, None))
    stack.callback(kernel.CloseHandle, job)
    set_info = _api(kernel, "SetInformationJobObject", w.BOOL, H, c.c_int, P, D)
    # Kill on close, one process, bounded committed memory, no desktop UI or clipboard.
    limits = _Limits(flags=0x2000 | 0x8 | 0x100, active=1, process_memory=memory)
    _ok(set_info(job, 9, c.byref(limits), c.sizeof(limits)))
    ui = D(0xff)
    _ok(set_info(job, 4, c.byref(ui), c.sizeof(ui)))
    return job


def _attributes(stack, kernel, security):
    init = _api(kernel, "InitializeProcThreadAttributeList", w.BOOL, P, D, D, P)
    size = SIZE()
    init(None, 1, 0, c.byref(size))
    buf = c.create_string_buffer(size.value)
    _ok(init(buf, 1, 0, c.byref(size)))
    stack.callback(_api(kernel, "DeleteProcThreadAttributeList", None, P), buf)
    update = _api(kernel, "UpdateProcThreadAttribute", w.BOOL, P, D, SIZE, P, SIZE, P, P)
    _ok(update(buf, 0, 0x20009, c.byref(security), c.sizeof(security), None, None))
    return buf


def _environment(python, output, device, budget=None):
    visible = ",".join(map(str, budget["gpu_ids"])) if budget else "0"
    system = os.environ["SystemRoot"]
    env = {"SystemRoot": system, "WINDIR": system, "PATH": str(python.parent) + ";" + system + r"\System32",
           "USERPROFILE": str(output), "LOCALAPPDATA": str(output), "APPDATA": str(output),
           "TMP": str(output), "TEMP": str(output), "HOME": str(output),
           "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
           "NUMEXPR_NUM_THREADS": "1", "CUBLAS_WORKSPACE_CONFIG": ":4096:8", "CUDA_CACHE_DISABLE": "1",
           "CUDA_VISIBLE_DEVICES": visible if device == "cuda" else "-1"}
    items = sorted(env.items(), key=lambda pair: pair[0].upper())
    return c.create_unicode_buffer("".join(key + "=" + val + "\0" for key, val in items) + "\0")


def consume_pause(root):
    """Only a fixed empty host-side marker can request a pause during the current attempt."""
    path = root / "pause.request"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    ensure_unlinked(path)
    if not path.is_file() or info.st_size or info.st_nlink != 1:
        raise ValueError("학습 일시정지 요청 파일이 올바르지 않습니다.")
    path.unlink()
    return True


def _wait(kernel, advapi, job, proc, timeout, slot):
    close = kernel.CloseHandle
    wait = _api(kernel, "WaitForSingleObject", D, H, D)
    try:
        _ok(_api(kernel, "AssignProcessToJobObject", w.BOOL, H, H)(job, proc.process))
        token, flag, length = H(), D(), D()
        _ok(_api(advapi, "OpenProcessToken", w.BOOL, H, D, P)(proc.process, 8, c.byref(token)))
        try:
            get_info = _api(advapi, "GetTokenInformation", w.BOOL, H, c.c_int, P, D, P)
            _ok(get_info(token, 29, c.byref(flag), c.sizeof(flag), c.byref(length)))
            if flag.value != 1:
                raise ValueError("AppContainer가 확인되지 않아 실험을 중지했습니다.")
        finally:
            close(token)
        if _api(kernel, "ResumeThread", D, H)(proc.thread) == 0xffffffff:
            raise c.WinError(c.get_last_error())
        # Periodically return to Python so Ctrl+C can interrupt a multi-hour run.
        end = time.monotonic() + timeout
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("격리 실험 실행 시간이 초과되었습니다.")
            status = wait(proc.process, max(1, min(500, int(remaining * 1000))))
            if status != 258:
                break
            if slot is not None and consume_pause(slot.parent):
                raise ValueError("학습을 일시정지했습니다. 재개 시 마지막 체크포인트가 없으면 처음부터 학습합니다.")
        if status:
            raise c.WinError(c.get_last_error())
        exit_code = D()
        _ok(_api(kernel, "GetExitCodeProcess", w.BOOL, H, P)(proc.process, c.byref(exit_code)))
        return exit_code.value
    finally:
        if wait(proc.process, 0):
            _api(kernel, "TerminateProcess", w.BOOL, H, D)(proc.process, 1)
            wait(proc.process, 5000)
        close(proc.thread)
        close(proc.process)


def run(folder, device, *, timeout=None, budget=None, slot=None, python_version=None):
    """Run the staged worker, never a command from a project or a user's installed Python."""
    limit = max_seconds(device, budget)
    timeout = limit if timeout is None else timeout
    if device not in ("cpu", "cuda") or type(timeout) is not int or not 1 <= timeout <= limit:
        raise ValueError("허용되지 않은 장치 또는 시간 제한입니다.")
    if slot is not None:
        ensure_unlinked(slot)
        if not budget or not slot.is_dir():
            raise ValueError("장시간 학습 체크포인트 경로가 잘못되었습니다.")
    python = interpreter(python_version or windows_versions()[0])
    env = environment(python)
    output = folder / "out"
    ensure_unlinked(output)
    output.mkdir()
    kernel = c.WinDLL("kernel32", use_last_error=True)
    advapi = c.WinDLL("advapi32", use_last_error=True)
    _api(kernel, "CloseHandle", w.BOOL, H)
    with ExitStack() as stack:
        sid, sid_text = _profile(stack, kernel, advapi)
        _acl(folder, sid_text, "RX")
        _acl(output, sid_text, "M")
        if slot is not None:
            _acl(slot, sid_text, "M")
        job = _job(stack, kernel, TRAINING_MEMORY if budget else MEMORY)
        read = _Capability(_read_capability(stack, kernel), 4)
        security = _Security(sid=sid, capabilities=c.addressof(read), count=1)
        attributes = _attributes(stack, kernel, security)
        info = _Startup(cb=c.sizeof(_Startup), attributes=c.addressof(attributes))
        proc = _Process()
        # The Windows venv launcher spawns a second process. Use its exact base executable
        # and explicitly supply only this environment's site-packages to the isolated worker.
        cmd = subprocess.list2cmdline([str(python), "-I", "-S", "-B", "-X", "utf8", str(folder / "worker.py"),
                                       device, str(env)])
        create = _api(kernel, "CreateProcessW", w.BOOL, W, w.LPWSTR, P, P, w.BOOL, D, P, W, P, P)
        # Suspended until job assignment and container token verification. No inherited handles.
        flags = 0x00000004 | 0x00000400 | 0x00080000 | 0x08000000
        _ok(create(str(python), c.create_unicode_buffer(cmd), None, None, False, flags,
                   _environment(python, output, device, budget), str(output), c.byref(info), c.byref(proc)))
        return _wait(kernel, advapi, job, proc, timeout, slot)
