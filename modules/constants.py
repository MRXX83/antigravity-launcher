"""
Constants and Environment Resolution Sub-Module (modules/constants.py)
Centralizes filesystem paths, base directories, PyInstaller bundle detection,
default ports, log filenames, process names, and network constants.
"""

import os
import sys
import subprocess
from typing import List, Optional

# --- Directory & Bundle Resolution ---

def get_base_dir() -> str:
    """
    Returns the project root directory.
    When running under PyInstaller (sys.frozen), returns the directory of the executable.
    In standard source execution, returns the directory 2 levels up from modules/constants.py.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_bundle_dir() -> str:
    """
    Returns the PyInstaller temporary extraction folder (_MEIPASS) or the base directory.
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", get_base_dir())
    return get_base_dir()


def get_data_dir() -> str:
    """
    Returns a writable data directory.
    Attempts to write to BASE_DIR first (portable mode).
    If BASE_DIR is read-only (e.g. Program Files), falls back to %LOCALAPPDATA%\\AntigravityLauncher.
    """
    base = get_base_dir()
    try:
        test_file = os.path.join(base, ".write_test")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test_file)
        return base
    except Exception:
        pass
    appdata = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AntigravityLauncher")
    os.makedirs(appdata, exist_ok=True)
    return appdata


BASE_DIR: str = get_base_dir()
BUNDLE_DIR: str = get_bundle_dir()
DATA_DIR: str = get_data_dir()

# Backward compatibility alias
SCRIPT_DIR: str = DATA_DIR

# --- Filesystem Paths ---

CONFIG_FILE: str = os.path.join(DATA_DIR, "configs.json")
RUNNING_XRAY_CONFIG: str = os.path.join(DATA_DIR, "running_xray.json")
RUNNING_SINGBOX_CONFIG: str = os.path.join(DATA_DIR, "running_singbox.json")
PID_FILE: str = os.path.join(DATA_DIR, "proxy.pid")
LOG_FILE: str = os.path.join(DATA_DIR, "core_log.txt")
TUN_LOG_FILE: str = os.path.join(DATA_DIR, "tun_log.txt")

WEBVIEW_CACHE_DIR: str = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
    "AntigravityLauncher",
    "webview_cache"
)


def find_ui_file() -> str:
    """Locates app_ui.html across bundle and base directory candidates."""
    candidates = [
        os.path.join(BUNDLE_DIR, "app_ui.html"),
        os.path.join(BASE_DIR, "app_ui.html"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app_ui.html"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return candidates[0]


def find_icon_file() -> str:
    """Locates icon.ico across bundle and base directory candidates."""
    for c in [os.path.join(BUNDLE_DIR, "icon.ico"), os.path.join(BASE_DIR, "icon.ico")]:
        if os.path.exists(c):
            return os.path.abspath(c)
    return os.path.join(BASE_DIR, "icon.ico")


HTML_FILE: str = find_ui_file()
ICON_FILE: str = find_icon_file()

# --- Network & Port Constants ---

DEFAULT_PROXY_PORT: int = 10850
DEFAULT_SOCKS_PORT: int = 10851
DEFAULT_PROXY_HOST: str = "127.0.0.1"
DEFAULT_PROXY_SERVER: str = f"{DEFAULT_PROXY_HOST}:{DEFAULT_PROXY_PORT}"
DEFAULT_BYPASS_LIST: str = "127.0.0.1;localhost;<local>;*.local;antigravity-unleash.goog"

GOOGLE_GENERATE_204_URL: str = "http://www.google.com/generate_204"
GOOGLE_OAUTH_TOKEN_URL: str = "https://oauth2.googleapis.com/token"

# --- Process & Binary Names ---

XRAY_EXE: str = "xray.exe"
SINGBOX_EXE: str = "nekobox_core.exe"
ANTIGRAVITY_EXE: str = "Antigravity.exe"

DEV_PROCESSES: List[str] = [
    "Antigravity.exe",
    "antigravity.exe",
    "OpenBot.exe",
    "openbot.exe",
    "Muse.Root.exe",
    "Muse.ChromeHost.exe",
    "Muse.FileWorker.exe",
    "language_server.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "python.exe",
    "pythonw.exe",
    "node.exe",
    "git.exe",
    "curl.exe",
    "wget.exe",
    "ssh.exe",
]

DIRECT_DOMAINS: List[str] = [
    "antigravity-unleash.goog",
]

# --- Process Detachment Flags ---

DETACHED_FLAGS: int = (
    subprocess.CREATE_NO_WINDOW
    | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
)

# --- TUN Adapter Settings ---

TUN_INTERFACE_NAME: str = "antigravity-tun"
TUN_IPV4_ADDRESS: str = "172.20.0.1/28"

# --- Windows Registry Keys ---

REG_KEY_PATH: str = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
REG_INTERNET_SETTINGS: str = REG_KEY_PATH

# WinINet Options
INTERNET_OPTION_SETTINGS_CHANGED: int = 39
INTERNET_OPTION_REFRESH: int = 37

__all__ = [
    "get_base_dir",
    "get_bundle_dir",
    "get_data_dir",
    "BASE_DIR",
    "BUNDLE_DIR",
    "DATA_DIR",
    "SCRIPT_DIR",
    "CONFIG_FILE",
    "RUNNING_XRAY_CONFIG",
    "RUNNING_SINGBOX_CONFIG",
    "PID_FILE",
    "LOG_FILE",
    "TUN_LOG_FILE",
    "WEBVIEW_CACHE_DIR",
    "find_ui_file",
    "find_icon_file",
    "HTML_FILE",
    "ICON_FILE",
    "DEFAULT_PROXY_PORT",
    "DEFAULT_SOCKS_PORT",
    "DEFAULT_PROXY_HOST",
    "DEFAULT_PROXY_SERVER",
    "DEFAULT_BYPASS_LIST",
    "GOOGLE_GENERATE_204_URL",
    "GOOGLE_OAUTH_TOKEN_URL",
    "XRAY_EXE",
    "SINGBOX_EXE",
    "ANTIGRAVITY_EXE",
    "DEV_PROCESSES",
    "DIRECT_DOMAINS",
    "DETACHED_FLAGS",
    "TUN_INTERFACE_NAME",
    "TUN_IPV4_ADDRESS",
    "REG_KEY_PATH",
    "REG_INTERNET_SETTINGS",
    "INTERNET_OPTION_SETTINGS_CHANGED",
    "INTERNET_OPTION_REFRESH",
]
