"""
App Detector Sub-Module
Locates Antigravity.exe across standard paths, process tables, shortcuts, or prompts user file dialog.
Ultra-fast execution: zero slow PowerShell subprocesses, instant file checks.
"""

import os
import re


def parse_lnk_fast(file_path):
    """Fast binary parsing of Windows .lnk files without launching slow PowerShell/WScript."""
    try:
        with open(file_path, "rb") as f:
            content = f.read()
            matches = re.findall(b'[a-zA-Z]:\\\\[^\\x00-\\x1f]+\\.exe', content)
            for cand in matches:
                p = cand.decode("utf-8", errors="ignore")
                if "antigravity.exe" in p.lower() and "launcher" not in p.lower() and os.path.exists(p):
                    return os.path.abspath(p)
    except Exception:
        pass
    return None

def _find_app_executable(exe_name, folder_names, shortcut_keyword, saved_path=None):
    """Shared detector for Electron/desktop apps across standard install paths and shortcuts."""
    if saved_path and os.path.exists(saved_path):
        return os.path.abspath(saved_path)

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    user_profile = os.environ.get("USERPROFILE", "")
    candidates = []
    for folder in folder_names:
        candidates.extend([
            os.path.join(local_appdata, "Programs", folder, exe_name),
            os.path.join(local_appdata, folder, exe_name),
        ])
    for env in ["ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"]:
        pf = os.environ.get(env, "")
        if pf:
            for folder in folder_names:
                candidates.append(os.path.join(pf, folder, exe_name))
                candidates.append(os.path.join(pf, "Programs", folder, exe_name))

    for drive in ["D:\\", "E:\\"]:
        if os.path.exists(drive):
            for folder in folder_names:
                candidates.append(os.path.join(drive, folder, exe_name))
                candidates.append(os.path.join(drive, "Programs", folder, exe_name))

    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)

    shortcut_dirs = [
        os.path.join(user_profile, "Desktop"),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
    ]
    for sdir in shortcut_dirs:
        if not os.path.exists(sdir):
            continue
        try:
            for item in os.listdir(sdir):
                if item.lower().endswith(".lnk") and shortcut_keyword in item.lower() and "launcher" not in item.lower():
                    found = parse_lnk_fast(os.path.join(sdir, item))
                    if found:
                        return found
        except Exception:
            pass

    return ""


def find_default_antigravity(saved_path=None):
    """Instant detection of Antigravity.exe across standard paths and shortcuts."""
    return _find_app_executable("Antigravity.exe", ["antigravity", "Antigravity"], "antigravity", saved_path)


def find_default_openbot(saved_path=None):
    """Instant detection of OpenBot.exe across standard paths and shortcuts."""
    return _find_app_executable("OpenBot.exe", ["OpenBot", "openbot"], "openbot", saved_path)


def find_default_muse():
    """Detect Microsoft Store / MSIX Muse AppUserModelID from Desktop shortcuts (no hardcoded user path)."""
    user_profile = os.environ.get("USERPROFILE", "")
    shortcut_dirs = [
        os.path.join(user_profile, "Desktop"),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
    ]
    for sdir in shortcut_dirs:
        if not os.path.exists(sdir):
            continue
        candidate = os.path.join(sdir, "Muse.lnk")
        if os.path.exists(candidate):
            try:
                with open(candidate, "rb") as f:
                    data = f.read()
                text_u16 = "".join(
                    s.decode("utf-16le", "ignore") + "\n"
                    for s in re.findall(b"(?:[\\x20-\\x7e]\\x00){5,}", data)
                )
                m = re.search(r"(Facebook\.Muse_[A-Za-z0-9]+![A-Za-z0-9_]+)", text_u16)
                if m:
                    return m.group(1)
            except Exception:
                pass
    return "Facebook.Muse_8xx8rvfyw5nnt!App"

def prompt_browse_antigravity():
    """Trigger a topmost native Win32 file picker to locate Antigravity.exe without Tkinter."""
    try:
        from .ui_bridge import pick_file_win32
        chosen = pick_file_win32(title="انتخاب فایل اجرایی Antigravity.exe")
        if chosen and os.path.exists(chosen):
            return os.path.abspath(chosen)
    except Exception:
        pass
    return ""


__all__ = [
    "find_default_antigravity",
    "find_default_openbot",
    "find_default_muse",
    "prompt_browse_antigravity",
    "parse_lnk_fast",
]
