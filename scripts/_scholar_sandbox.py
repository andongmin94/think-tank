"""Run one experiment in a fresh Windows AppContainer with no network capabilities."""

from contextlib import ExitStack
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path
import subprocess
import uuid

from _publication_files import ensure_unlinked


ROOT = Path(__file__).absolute().parents[1] / ".experiment"
TIMEOUT = 600
MEMORY = 12 * 1024**3


def interpreter():
    if os.name != "nt" or c.sizeof(c.c_void_p) != 8:
        raise ValueError("격리 Python 실험에는 64비트 Windows와 64비트 Python이 필요합니다.")
    ensure_unlinked(ROOT / "python")
    ensure_unlinked(ROOT / "packages")
    candidates = list((ROOT / "python").glob("cpython-3.12.*-windows-x86_64-none/python.exe"))
    if len(candidates) != 1 or not (ROOT / "packages" / "torch").is_dir():
        raise ValueError("실험 환경이 없습니다. Think Tank에서 python scripts/setup_experiments.py --device cpu 또는 cuda를 실행하세요.")
    ensure_unlinked(candidates[0])
    return candidates[0]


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


def allow_runtime_read():
    """One grant on the dedicated interpreter and packages, only during explicit setup."""
    python = interpreter()
    kernel = c.WinDLL("kernel32", use_last_error=True)
    advapi = c.WinDLL("advapi32", use_last_error=True)
    with ExitStack() as stack:
        sid = _sid_text(stack, kernel, advapi, _read_capability(stack, kernel))
        for root in (python.parent, ROOT / "packages"):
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


def _job(stack, kernel):
    job = _ok(_api(kernel, "CreateJobObjectW", H, P, W)(None, None))
    stack.callback(kernel.CloseHandle, job)
    set_info = _api(kernel, "SetInformationJobObject", w.BOOL, H, c.c_int, P, D)
    # Kill on close, one process, bounded committed memory, no desktop UI or clipboard.
    limits = _Limits(flags=0x2000 | 0x8 | 0x100, active=1, process_memory=MEMORY)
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


def _environment(python, output, device):
    system = os.environ["SystemRoot"]
    env = {"SystemRoot": system, "WINDIR": system, "PATH": str(python.parent) + ";" + system + r"\System32",
           "USERPROFILE": str(output), "LOCALAPPDATA": str(output), "APPDATA": str(output),
           "TMP": str(output), "TEMP": str(output), "HOME": str(output),
           "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
           "NUMEXPR_NUM_THREADS": "1", "CUBLAS_WORKSPACE_CONFIG": ":4096:8", "CUDA_CACHE_DISABLE": "1",
           "CUDA_VISIBLE_DEVICES": "0" if device == "cuda" else "-1"}
    items = sorted(env.items(), key=lambda pair: pair[0].upper())
    return c.create_unicode_buffer("".join(key + "=" + val + "\0" for key, val in items) + "\0")


def _wait(kernel, advapi, job, proc, timeout):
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
        status = wait(proc.process, timeout * 1000)
        if status == 258:
            raise TimeoutError("격리 실험 실행 시간이 초과되었습니다.")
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


def run(folder, device, *, timeout=TIMEOUT):
    """Run the staged worker, never a command from a project or a user's installed Python."""
    python = interpreter()
    output = folder / "out"
    ensure_unlinked(output)
    output.mkdir()
    if device not in ("cpu", "cuda") or not 1 <= timeout <= TIMEOUT:
        raise ValueError("허용되지 않은 장치 또는 시간 제한입니다.")
    kernel = c.WinDLL("kernel32", use_last_error=True)
    advapi = c.WinDLL("advapi32", use_last_error=True)
    _api(kernel, "CloseHandle", w.BOOL, H)
    with ExitStack() as stack:
        sid, sid_text = _profile(stack, kernel, advapi)
        _acl(folder, sid_text, "RX")
        _acl(output, sid_text, "M")
        job = _job(stack, kernel)
        read = _Capability(_read_capability(stack, kernel), 4)
        security = _Security(sid=sid, capabilities=c.addressof(read), count=1)
        attributes = _attributes(stack, kernel, security)
        info = _Startup(cb=c.sizeof(_Startup), attributes=c.addressof(attributes))
        proc = _Process()
        cmd = subprocess.list2cmdline([str(python), "-I", "-S", "-B", "-X", "utf8", str(folder / "worker.py"), device])
        create = _api(kernel, "CreateProcessW", w.BOOL, W, w.LPWSTR, P, P, w.BOOL, D, P, W, P, P)
        # Suspended until job assignment and container token verification. No inherited handles.
        flags = 0x00000004 | 0x00000400 | 0x00080000 | 0x08000000
        _ok(create(str(python), c.create_unicode_buffer(cmd), None, None, False, flags,
                   _environment(python, output, device), str(output), c.byref(info), c.byref(proc)))
        return _wait(kernel, advapi, job, proc, timeout)
