"""
Process Daemon Engine for Windows (modules/process_daemon.py)
Provides low-level Windows process detachment, descriptor hygiene, handle inheritance
prevention, and reliable PID/port lifecycle management.
"""

import os
import sys
import time
import socket
import subprocess
import ctypes
from ctypes import wintypes
from typing import Optional, List, Set

# Win32 Process Detachment & Group Flags
DETACHED_FLAGS = (
    subprocess.CREATE_NO_WINDOW
    | subprocess.DETACHED_PROCESS
    | subprocess.CREATE_NEW_PROCESS_GROUP
)

# Optional Win32 Job breakaway flag (0x01000000)
CREATE_BREAKAWAY_FROM_JOB = 0x01000000

# Win32 Constants for ctypes process inspection & termination
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x00000102
WAIT_OBJECT_0 = 0x00000000
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87

_kernel32 = ctypes.windll.kernel32
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.TerminateProcess.restype = wintypes.BOOL
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD)
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


def spawn_detached_process(
    cmd: List[str],
    cwd: Optional[str] = None,
    env: Optional[dict] = None,
    log_file: Optional[str] = None
) -> int:
    """
    Spawns a process completely detached from parent console, job group, and streams.
    
    Guarantees:
    - Runs independently with DETACHED_PROCESS and CREATE_NEW_PROCESS_GROUP.
    - Suppresses console window with CREATE_NO_WINDOW.
    - Prevents file handle leaks: closes parent log descriptors immediately after spawn.
    - Full stream isolation: redirects stdin to DEVNULL, stdout/stderr to log or DEVNULL.
    - Returns child PID.
    """
    if not cmd or not isinstance(cmd, list):
        raise ValueError("cmd must be a non-empty list of command arguments")

    target_env = env if env is not None else os.environ.copy()
    flags_breakaway = DETACHED_FLAGS | CREATE_BREAKAWAY_FROM_JOB

    if log_file:
        os.makedirs(os.path.dirname(os.path.abspath(log_file)), exist_ok=True)
        # Open in append mode; parent descriptor is closed in finally block immediately after Popen
        log_fd = open(log_file, "a", encoding="utf-8", errors="replace")
        try:
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=target_env,
                    stdin=subprocess.DEVNULL,
                    stdout=log_fd,
                    stderr=subprocess.STDOUT,
                    creationflags=flags_breakaway,
                    close_fds=True
                )
            except OSError as err:
                if getattr(err, 'winerror', None) == ERROR_ACCESS_DENIED or isinstance(err, PermissionError):
                    # Job object does not allow breakaway; fallback to standard DETACHED_FLAGS
                    proc = subprocess.Popen(
                        cmd,
                        cwd=cwd,
                        env=target_env,
                        stdin=subprocess.DEVNULL,
                        stdout=log_fd,
                        stderr=subprocess.STDOUT,
                        creationflags=DETACHED_FLAGS,
                        close_fds=True
                    )
                else:
                    raise
            return proc.pid
        finally:
            log_fd.close()
    else:
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=target_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags_breakaway,
                close_fds=True
            )
        except OSError as err:
            if getattr(err, 'winerror', None) == ERROR_ACCESS_DENIED or isinstance(err, PermissionError):
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=target_env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=DETACHED_FLAGS,
                    close_fds=True
                )
            else:
                raise
        return proc.pid


def is_pid_alive(pid: int, expected_name: Optional[str] = None) -> bool:
    """
    Returns True if PID is alive (and optionally matches expected_name).
    Uses high-speed native Win32 ctypes API with psutil fallback.
    """
    if pid <= 0:
        return False

    # Try psutil if available
    try:
        import psutil
        p = psutil.Process(pid)
        if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
            return False
        if expected_name:
            return expected_name.lower() in p.name().lower()
        return True
    except (ImportError, Exception):
        pass

    # Native Win32 API inspection (sub-millisecond, pure standard library)
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
    if not handle:
        err = _kernel32.GetLastError()
        if err == ERROR_ACCESS_DENIED:
            # Process exists with restricted permissions (e.g. system/elevated)
            return True if not expected_name else False
        return False

    try:
        # Check if process is still running (WAIT_TIMEOUT means still executing)
        wait_res = _kernel32.WaitForSingleObject(handle, 0)
        if wait_res != WAIT_TIMEOUT:
            return False

        if expected_name:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                actual_name = os.path.basename(buf.value).lower()
                return expected_name.lower() in actual_name
            return False

        return True
    finally:
        _kernel32.CloseHandle(handle)


def terminate_pid(pid: int, force: bool = True, timeout: float = 3.0) -> bool:
    """
    Safely terminates a process by PID.
    Employs native Win32 TerminateProcess, psutil recursive tree kill, and taskkill /F /T fallback.
    Returns True if process is confirmed dead.
    """
    if pid <= 0 or pid == os.getpid():
        return False

    if not is_pid_alive(pid):
        return True

    # 1. Attempt tree termination via psutil if present
    try:
        import psutil
        p = psutil.Process(pid)
        for child in p.children(recursive=True):
            try:
                child.kill() if force else child.terminate()
            except Exception:
                pass
        p.kill() if force else p.terminate()
    except Exception:
        pass

    # 2. Native Win32 TerminateProcess
    handle = _kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, pid)
    if handle:
        try:
            _kernel32.TerminateProcess(handle, 1)
            _kernel32.WaitForSingleObject(handle, int(min(timeout, 1.0) * 1000))
        finally:
            _kernel32.CloseHandle(handle)

    # 3. If still alive and force=True, execute taskkill tree kill
    if force and is_pid_alive(pid):
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=2.0
            )
        except Exception:
            pass

    # 4. Verify termination within timeout
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_pid_alive(pid):
            return True
        time.sleep(0.05)

    return not is_pid_alive(pid)


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """Checks whether a TCP port is currently accepting connections."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        return s.connect_ex((host, port)) == 0


def can_bind_port(port: int, host: str = "127.0.0.1") -> bool:
    """Attempts to bind to the specified host and TCP port to verify availability."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except Exception:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


def terminate_processes_by_port(port: int, timeout: float = 3.0) -> bool:
    """
    Finds and terminates any process listening on the given TCP port.
    Uses netstat parsing and psutil inspection, then terminates PIDs and verifies port release.
    """
    if not (1 <= port <= 65535):
        return False

    target_pids: Set[int] = set()

    # 1. Try psutil net_connections - match ANY connection holding this local port
    try:
        import psutil
        for conn in psutil.net_connections(kind="tcp"):
            if conn.laddr and conn.laddr.port == port:
                if conn.pid and conn.pid > 0 and conn.pid != os.getpid():
                    target_pids.add(conn.pid)
    except Exception:
        pass

    # 2. Try netstat parsing (no shell=True, immune to shell injections)
    # Include -q flag to capture sockets in BOUND or non-active states
    try:
        out = subprocess.check_output(
            ["netstat", "-ano", "-p", "tcp", "-q"],
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            parts = line.strip().split()
            if len(parts) >= 4 and parts[0].upper() == "TCP":
                local_port = parts[1].rsplit(":", 1)[-1]
                if local_port.isdigit() and int(local_port) == port:
                    pid_str = parts[-1]
                    if pid_str.isdigit():
                        candidate_pid = int(pid_str)
                        if candidate_pid > 0 and candidate_pid != os.getpid():
                            target_pids.add(candidate_pid)
    except Exception:
        pass

    # Terminate gathered PIDs
    for pid in target_pids:
        terminate_pid(pid, force=True)

    # Wait and verify port is released
    deadline = time.time() + timeout
    while time.time() < deadline:
        if can_bind_port(port, "127.0.0.1"):
            return True
        time.sleep(0.1)

    return can_bind_port(port, "127.0.0.1")
