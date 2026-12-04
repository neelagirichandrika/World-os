"""Run the GLB parser in a child process with a time limit, a memory limit and no secrets.

The parent never parses an upload itself. A crash, a hang or a memory blow-up in the parser ends
only the child. Limits:
- time: `timeout_s`, enforced on every platform (the child is killed);
- memory: RLIMIT_AS on POSIX; a Windows job object with a per-process memory limit on Windows. If
  the limit cannot be applied the child is killed and the import fails (it never runs unlimited);
- environment: WORLDOS_* settings and anything that looks like a credential are removed.

Not done here: blocking network access and a read-only filesystem. Those are container or task
settings (docs/SECURITY.md section 0).
"""

import json
import os
import subprocess  # noqa: S404 - fixed argv, no shell, no user-controlled arguments
import sys
from pathlib import Path
from typing import Any, Literal

from .glb import ExtractedNode, Extraction, InvalidAsset, LoaderLimits

MAX_OUTPUT_BYTES = 20 * 1024 * 1024
_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")


class WorkerFailure(RuntimeError):
    """The child timed out, crashed or returned unusable output. The message is safe to show."""


def _scrubbed_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper.startswith(("WORLDOS_", "AWS_")) or any(h in upper for h in _SECRET_HINTS):
            continue
        env[key] = value
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _worker_interpreter(env: dict[str, str]) -> str:
    """The interpreter that runs the worker.

    On Windows a virtualenv's python.exe is a launcher that starts the real interpreter as a
    child process. A job object only limits processes created after the assignment, so the launcher
    would leave a race. The worker needs only the standard library plus this package, so on Windows
    the real interpreter is started directly and given the package's location on PYTHONPATH."""
    if os.name != "nt":
        return sys.executable
    base = getattr(sys, "_base_executable", sys.executable)
    package_parent = str(Path(__file__).resolve().parents[1])
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = package_parent + (os.pathsep + existing if existing else "")
    return str(base)


def _posix_limit(megabytes: int) -> Any:
    if os.name != "posix":
        return None

    def apply() -> None:
        import resource

        limit = megabytes * 1024 * 1024
        # POSIX only; mypy on Windows does not know these names.
        resource.setrlimit(  # type: ignore[attr-defined,unused-ignore]
            resource.RLIMIT_AS,  # type: ignore[attr-defined,unused-ignore]
            (limit, limit),
        )

    return apply


def _windows_memory_job(pid: int, megabytes: int) -> Any:
    """Put process `pid` in a new job object with a per-process memory limit. Returns the job
    handle (close it when the process is done). Raises OSError if any step fails."""
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [  # noqa: RUF012
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_uint64)
            for name in (  # noqa: RUF012
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [  # noqa: RUF012
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    job_limit_process_memory = 0x00000100
    job_limit_kill_on_close = 0x00002000
    extended_limit_information = 9
    process_set_quota = 0x0100
    process_terminate = 0x0001

    k32: Any = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined,unused-ignore]
    process = None
    try:
        info = ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = job_limit_process_memory | job_limit_kill_on_close
        info.ProcessMemoryLimit = megabytes * 1024 * 1024
        if not k32.SetInformationJobObject(
            job, extended_limit_information, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined,unused-ignore]
        process = k32.OpenProcess(process_set_quota | process_terminate, False, pid)
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined,unused-ignore]
        if not k32.AssignProcessToJobObject(job, process):
            raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined,unused-ignore]
    except OSError:
        k32.CloseHandle(job)
        raise
    finally:
        if process:
            k32.CloseHandle(process)

    def close() -> None:
        k32.CloseHandle(job)

    return close


def run_limited(
    argv: list[str],
    data: bytes,
    *,
    timeout_s: float,
    memory_mb: int,
    env: dict[str, str],
) -> tuple[int, bytes]:
    """Run `argv` with `data` on stdin under the time and memory limits.

    Returns (exit code, stdout). Raises WorkerFailure on timeout, on a start failure, or when the
    memory limit could not be applied."""
    try:
        proc = subprocess.Popen(  # noqa: S603
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            preexec_fn=_posix_limit(memory_mb),  # noqa: PLW1509
        )
    except OSError as exc:
        raise WorkerFailure("the import worker could not be started") from exc

    release = None
    try:
        if os.name == "nt":
            try:
                release = _windows_memory_job(proc.pid, memory_mb)
            except OSError as exc:
                raise WorkerFailure("the import worker could not be limited") from exc
        try:
            out, _ = proc.communicate(data, timeout=timeout_s)
        except subprocess.TimeoutExpired as exc:
            raise WorkerFailure("the file took too long to process") from exc
        except OSError as exc:  # broken pipe: the child exited before reading everything
            out = b""
            proc.wait()
            if proc.returncode in (0, None):
                raise WorkerFailure("the import worker stopped unexpectedly") from exc
        return proc.returncode, out
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if release is not None:
            release()


def extract_in_subprocess(
    data: bytes,
    limits: LoaderLimits | None = None,
    *,
    kind: Literal["glb", "gltf"] = "glb",
    timeout_s: float = 30.0,
    memory_mb: int = 1024,
) -> Extraction:
    """Validate and extract `data` in a child process. Raises InvalidAsset or WorkerFailure."""
    limits = limits or LoaderLimits()
    cap = limits.max_bytes if kind == "glb" else limits.max_gltf_bytes
    if len(data) > cap:
        raise InvalidAsset("too_large", f"file is larger than {cap} bytes")
    env = _scrubbed_env()
    argv = [
        _worker_interpreter(env),
        "-m",
        "worldos_loader.worker",
        kind,
        str(limits.max_bytes),
        str(limits.max_gltf_bytes),
    ]
    code, stdout = run_limited(argv, data, timeout_s=timeout_s, memory_mb=memory_mb, env=env)

    if len(stdout) > MAX_OUTPUT_BYTES:
        raise WorkerFailure("the import worker produced too much output")
    if code not in (0, 3):
        raise WorkerFailure("the import worker crashed while reading the file")
    try:
        payload = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise WorkerFailure("the import worker returned unreadable output") from exc
    if code == 3:
        err = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise InvalidAsset(str(err.get("code", "invalid")), str(err.get("message", "invalid file")))
    return _rebuild(payload)


def _rebuild(payload: object) -> Extraction:
    if not isinstance(payload, dict):
        raise WorkerFailure("the import worker returned unexpected output")
    try:
        nodes = [
            ExtractedNode(
                name=str(n["name"]),
                node_path=str(n["node_path"]),
                entity_type=str(n["entity_type"]),
                type_guessed=bool(n["type_guessed"]),
                position=_triple(n["position"]),
                box_min=_triple(n["box_min"]) if n["box_min"] is not None else None,
                box_max=_triple(n["box_max"]) if n["box_max"] is not None else None,
                is_obstacle=bool(n["is_obstacle"]),
            )
            for n in payload["nodes"]
        ]
        return Extraction(
            nodes=nodes,
            warnings=[str(w) for w in payload["warnings"]],
            skipped=int(payload["skipped"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise WorkerFailure("the import worker returned unexpected output") from exc


def _triple(value: object) -> tuple[float, float, float]:
    if not isinstance(value, list | tuple) or len(value) != 3:
        raise ValueError("expected three numbers")
    return (float(value[0]), float(value[1]), float(value[2]))
