"""
Shared Test Infrastructure & Fixtures for Antigravity Launcher E2E Test Suite
Provides Win32 registry safety guards, isolated port allocators, process lifecycle checks,
and mock launcher/proxy runtime environments.
"""

import os
import sys
import time
import socket
import ctypes
import winreg
import subprocess
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Optional, Tuple, Dict, Any

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
STILL_ACTIVE = 259


class RegistryGuard:
    """
    Context manager and test fixture that saves Windows Internet Settings proxy
    registry values before a test and restores them on teardown.
    """
    KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

    def __init__(self):
        self.saved_values: Dict[str, Any] = {}

    def __enter__(self):
        self.save()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.restore()

    def save(self):
        self.saved_values.clear()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.KEY_PATH, 0, winreg.KEY_READ) as key:
                info = winreg.QueryInfoKey(key)
                for i in range(info[1]):
                    name, val, val_type = winreg.EnumValue(key, i)
                    if name in ("ProxyEnable", "ProxyServer", "ProxyOverride"):
                        self.saved_values[name] = (val, val_type)
        except Exception as e:
            # If key cannot be read, default ProxyEnable to 0
            self.saved_values["ProxyEnable"] = (0, winreg.REG_DWORD)

    def restore(self):
        if not self.saved_values:
            return
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.KEY_PATH, 0, winreg.KEY_WRITE) as key:
                for name, (val, val_type) in self.saved_values.items():
                    try:
                        winreg.SetValueEx(key, name, 0, val_type, val)
                    except Exception:
                        pass
            # Trigger refresh
            try:
                ctypes.windll.Wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
                ctypes.windll.Wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)
            except Exception:
                pass
        except Exception:
            pass


def is_pid_alive_win32(pid: int) -> bool:
    """Accurately checks if a Windows process PID is currently running."""
    if pid <= 0:
        return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return exit_code.value == STILL_ACTIVE
        return False
    finally:
        kernel32.CloseHandle(handle)


def terminate_pid_safe(pid: int, force: bool = True) -> bool:
    """Terminates a process safely using Win32 API or taskkill."""
    if not is_pid_alive_win32(pid):
        return True
    try:
        flags = "/F" if force else ""
        cmd = ["taskkill", "/PID", str(pid)]
        if force:
            cmd.insert(1, "/F")
        subprocess.run(cmd, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(0.1)
        return not is_pid_alive_win32(pid)
    except Exception:
        return False


def get_free_port(start_port: int = 18000, avoid_ports: tuple = (10850, 10851)) -> int:
    """Finds an unused TCP port on localhost that is safe for test execution."""
    for port in range(start_port, start_port + 500):
        if port in avoid_ports:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    # Fallback to ephemeral port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class MockProxyHandler(BaseHTTPRequestHandler):
    """
    HTTP proxy request handler for testing connectivity and HTTP 204 responses.
    Handles standard HTTP GET (with full URL) and CONNECT methods.
    """
    def do_GET(self):
        # Route Google generate_204 to HTTP 204 No Content
        if "generate_204" in self.path or self.path == "/generate_204":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        
        # Default response
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        body = b"Mock Proxy OK"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_CONNECT(self):
        # For HTTPS tunnels in mock tests
        self.send_response(200, "Connection Established")
        self.end_headers()

    def log_message(self, format, *args):
        # Silence HTTP server logs during tests
        pass


class MockProxyServer:
    """
    Lightweight embedded HTTP proxy server returning HTTP 204 for offline deterministic tests.
    """
    def __init__(self, port: Optional[int] = None):
        self.port = port or get_free_port()
        self.server: Optional[HTTPServer] = None
        self.thread: Optional[threading.Thread] = None

    def start(self):
        self.server = HTTPServer(("127.0.0.1", self.port), MockProxyHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        # Wait until port is open
        for _ in range(20):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.05)

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)
            self.thread = None
