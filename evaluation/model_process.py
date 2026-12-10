"""Run one evaluation harness and terminate only its own descendants on timeout."""
import os
from pathlib import Path
import signal
import subprocess
import sys


def windows_job(process):
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("working_set_min", ctypes.c_size_t), ("working_set_max", ctypes.c_size_t),
                    ("process_limit", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                    ("memory_limits_and_peaks", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    set_info = kernel.SetInformationJobObject
    set_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    assign = kernel.AssignProcessToJobObject
    assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    job = create(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    # JobObjectExtendedLimitInformation / JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
    limits = ExtendedLimits()
    limits.basic.flags = 0x2000
    if not set_info(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)) or not assign(job, int(process._handle)):
        error = ctypes.WinError(ctypes.get_last_error())
        close(job)
        raise error
    return lambda: close(job)


def run_harness(command, prompt, cwd, timeout):
    windows = os.name == "nt"
    # The Windows worker waits for stdin before spawning any descendants. Attach
    # it to the private job before releasing that gate, including for .cmd files.
    args = [sys.executable, str(Path(__file__).resolve()), *command] if windows else command
    with subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf8", errors="replace", start_new_session=not windows,
                          creationflags=subprocess.CREATE_NO_WINDOW if windows else 0) as process:
        close = None
        try:
            if windows:
                try:
                    close = windows_job(process)
                except OSError:
                    process.kill()
                    raise
            out, err = process.communicate(prompt, timeout=timeout)
        except BaseException:
            if windows and close:
                close()
                close = None
            elif not windows:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.communicate()
            raise
        finally:
            if close:
                close()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command, output=out, stderr=err)
        return subprocess.CompletedProcess(command, process.returncode, out, err)


if __name__ == "__main__":
    data = sys.stdin.buffer.read()
    if not data:
        raise SystemExit("Missing evaluation prompt")
    raise SystemExit(subprocess.run(sys.argv[1:], input=data).returncode)
