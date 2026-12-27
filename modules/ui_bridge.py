"""
UI Bridge & IPC Module (modules/ui_bridge.py)
Exposes GatewayBridge to PyWebView JavaScript API and provides pure Win32
clipboard and file dialog integration without importing Tkinter.
"""

import os
import sys
import socket
import time
import threading
import ctypes
from ctypes import wintypes
from typing import Optional, Dict, Any, List

from . import config_store
from . import config_parser
from . import system_proxy
from . import network_tester
from . import app_detector
from . import proxy_daemon
from . import app_launcher

# ---------------------------------------------------------------------------
# Win32 Native Clipboard & File Dialog Interop (Zero Tkinter Dependencies)
# ---------------------------------------------------------------------------

CF_UNICODETEXT = 13
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE

kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL

_clipboard_lock = threading.Lock()


def get_clipboard_text() -> str:
    """Reads Unicode text from Windows clipboard via Win32 API without loading Tkinter in a thread-safe manner."""
    with _clipboard_lock:
        for _ in range(12):
            if user32.OpenClipboard(None):
                try:
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if not handle:
                        return ""
                    ptr = kernel32.GlobalLock(handle)
                    if not ptr:
                        return ""
                    try:
                        return ctypes.c_wchar_p(ptr).value or ""
                    finally:
                        kernel32.GlobalUnlock(handle)
                finally:
                    user32.CloseClipboard()
            time.sleep(0.02)
        return ""


read_clipboard_win32 = get_clipboard_text


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", wintypes.LPVOID),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", wintypes.LPVOID),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD)
    ]


def pick_file_win32(title: str = "انتخاب فایل اجرایی Antigravity.exe", initial_dir: str = "") -> str:
    """Opens a native Windows Open File Dialog via comdlg32 without Tkinter."""
    try:
        comdlg32 = ctypes.windll.comdlg32
        buffer = ctypes.create_unicode_buffer(1024)
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = None
        ofn.lpstrFilter = "Antigravity Executable (Antigravity.exe;*.exe)\0Antigravity.exe;*.exe\0All Files (*.*)\0*.*\0\0"
        ofn.lpstrFile = ctypes.cast(buffer, wintypes.LPWSTR)
        ofn.nMaxFile = 1024
        if initial_dir and os.path.exists(initial_dir):
            ofn.lpstrInitialDir = initial_dir
        ofn.lpstrTitle = title
        # OFN_EXPLORER (0x00080000) | OFN_FILEMUSTEXIST (0x00001000) | OFN_PATHMUSTEXIST (0x00000800)
        ofn.Flags = 0x00080000 | 0x00001000 | 0x00000800

        if comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return buffer.value
    except Exception:
        pass
    return ""


# ---------------------------------------------------------------------------
# GatewayBridge IPC Implementation
# ---------------------------------------------------------------------------

class GatewayBridge:
    def __init__(self, window=None):
        self._window = window
        self.settings = config_store.load_settings()
        self.port = self.settings.get("proxy_port", 10850)
        self.latencies = {}

    def get_initial_data(self):
        self.settings = config_store.load_settings()
        is_running = proxy_daemon.is_core_running(self.port)

        active_id = self.settings.get("active_config_id", "")
        if not active_id and self.settings.get("configs"):
            active_id = self.settings["configs"][0]["id"]
            self.settings["active_config_id"] = active_id
            config_store.save_settings(self.settings)

        app_p = self.settings.get("antigravity_path", "")
        if not app_p or not os.path.exists(app_p):
            detected = app_detector.find_default_antigravity()
            if detected and os.path.exists(detected):
                app_p = detected
                self.settings["antigravity_path"] = app_p
                config_store.save_settings(self.settings)

        ob_p = self.settings.get("openbot_path", "")
        if not ob_p or not os.path.exists(ob_p):
            detected_ob = app_detector.find_default_openbot()
            if detected_ob and os.path.exists(detected_ob):
                ob_p = detected_ob
                self.settings["openbot_path"] = ob_p
                config_store.save_settings(self.settings)

        muse_id = app_detector.find_default_muse()

        return {
            "is_running": is_running,
            "active_id": active_id,
            "enable_tun": self.settings.get("enable_tun", False),
            "enable_system_proxy": self.settings.get("enable_system_proxy", True),
            "proxy_port": self.port,
            "configs": self.settings.get("configs", []),
            "latencies": self.latencies,
            "antigravity_path": app_p or "",
            "antigravity_found": bool(app_p and os.path.exists(app_p)),
            "openbot_path": ob_p or "",
            "openbot_found": bool(ob_p and os.path.exists(ob_p)),
            "muse_app_id": muse_id or "",
            "muse_found": bool(muse_id),
            "direct_rules": self.settings.get("direct_rules", []),
        }

    def browse_antigravity_path(self):
        chosen = None
        try:
            if self._window and hasattr(self._window, "create_file_dialog"):
                result = self._window.create_file_dialog(
                    dialog_type=10,  # webview.OPEN_DIALOG
                    directory="",
                    allow_multiple=False,
                    file_types=("Antigravity Executable (Antigravity.exe;*.exe)", "All Files (*.*)")
                )
                if result and len(result) > 0:
                    chosen = result[0]
            if not chosen:
                chosen = pick_file_win32()
        except Exception:
            chosen = pick_file_win32()

        if chosen and os.path.exists(chosen):
            p = os.path.abspath(chosen)
            self.settings["antigravity_path"] = p
            config_store.save_settings(self.settings)
            return {"success": True, "path": p}
        return {"success": False, "path": self.settings.get("antigravity_path", "")}

    def get_status(self):
        return {
            "is_running": proxy_daemon.is_core_running(self.port),
            "active_id": self.settings.get("active_config_id", ""),
            "enable_tun": self.settings.get("enable_tun", False),
            "enable_system_proxy": self.settings.get("enable_system_proxy", True),
        }

    def set_active_node(self, cid):
        self.settings["active_config_id"] = cid
        config_store.save_settings(self.settings)

        if proxy_daemon.is_core_running(self.port):
            cfg = next((c for c in self.settings.get("configs", []) if c["id"] == cid), None)
            if cfg:
                def _restart():
                    proxy_daemon.start_proxy(
                        cfg["url"],
                        proxy_port=self.port,
                        core_path=self.settings.get("core_path"),
                        enable_tun=self.settings.get("enable_tun", False),
                        enable_system_proxy=self.settings.get("enable_system_proxy", True),
                        direct_rules=self.settings.get("direct_rules", [])
                    )
                threading.Thread(target=_restart, daemon=True).start()
        return True

    def set_tun_mode(self, enabled):
        self.settings["enable_tun"] = bool(enabled)
        config_store.save_settings(self.settings)
        if proxy_daemon.is_core_running(self.port):
            cid = self.settings.get("active_config_id", "")
            cfg = next((c for c in self.settings.get("configs", []) if c["id"] == cid), None)
            if cfg:
                def _restart_tun():
                    proxy_daemon.start_proxy(
                        cfg["url"],
                        proxy_port=self.port,
                        core_path=self.settings.get("core_path"),
                        enable_tun=self.settings.get("enable_tun", False),
                        enable_system_proxy=self.settings.get("enable_system_proxy", True),
                        direct_rules=self.settings.get("direct_rules", [])
                    )
                threading.Thread(target=_restart_tun, daemon=True).start()
        return True

    def set_direct_rules(self, raw_rules):
        rules = config_store.set_direct_rules(raw_rules)
        self.settings["direct_rules"] = rules
        restarted = False
        if proxy_daemon.is_core_running(self.port):
            cid = self.settings.get("active_config_id", "")
            cfg = next((c for c in self.settings.get("configs", []) if c["id"] == cid), None)
            if cfg:
                def _restart_direct():
                    proxy_daemon.start_proxy(
                        cfg["url"],
                        proxy_port=self.port,
                        core_path=self.settings.get("core_path"),
                        enable_tun=self.settings.get("enable_tun", False),
                        enable_system_proxy=self.settings.get("enable_system_proxy", True),
                        direct_rules=rules
                    )
                threading.Thread(target=_restart_direct, daemon=True).start()
                restarted = True
        return {"success": True, "rules": rules, "count": len(rules), "restarted": restarted}

    def set_system_proxy_mode(self, enabled):
        self.settings["enable_system_proxy"] = bool(enabled)
        config_store.save_settings(self.settings)
        if proxy_daemon.is_core_running(self.port):
            system_proxy.set_system_proxy(bool(enabled), f"127.0.0.1:{self.port}")
        return True

    def start_core(self, cid, tun_mode):
        self.settings["active_config_id"] = cid
        self.settings["enable_tun"] = bool(tun_mode)
        config_store.save_settings(self.settings)

        cfg = next((c for c in self.settings.get("configs", []) if c["id"] == cid), None)
        if not cfg and self.settings.get("configs"):
            cfg = self.settings["configs"][0]

        if not cfg:
            return {"success": False, "message": "هیچ کانفیگی یافت نشد."}

        ok, msg = proxy_daemon.start_proxy(
            cfg["url"],
            proxy_port=self.port,
            core_path=self.settings.get("core_path"),
            enable_tun=bool(tun_mode),
            enable_system_proxy=self.settings.get("enable_system_proxy", True),
            direct_rules=self.settings.get("direct_rules", [])
        )
        return {"success": ok, "message": msg}

    def stop_core(self):
        return proxy_daemon.stop_proxy(self.port)

    def ping_node(self, cid):
        cfg = next((c for c in self.settings.get("configs", []) if c["id"] == cid), None)
        if not cfg:
            return "Fail"

        # If proxy is currently running and active node is being pinged, test HTTP through proxy
        if proxy_daemon.is_core_running(self.port) and cid == self.settings.get("active_config_id"):
            ok, msg = network_tester.test_connection(self.port, timeout=3.0)
            res = msg if ok else "Fail"
            self.latencies[cid] = res
            return res

        # Otherwise, test TCP connection directly to server endpoint (supports IPv4, IPv6, and VMess)
        host_port = config_parser.extract_host_port(cfg.get("url", ""))
        if host_port:
            host, port = host_port
            t0 = time.time()
            try:
                with socket.create_connection((host, port), timeout=2.5):
                    latency = int((time.time() - t0) * 1000)
                    res = f"{latency} ms"
                    self.latencies[cid] = res
                    return res
            except Exception:
                self.latencies[cid] = "تایم‌اوت"
                return "تایم‌اوت"

        self.latencies[cid] = "Fail"
        return "Fail"

    def test_ai_route(self):
        if not proxy_daemon.is_core_running(self.port):
            return {"running": False, "ok_204": False, "msg_204": "غیرفعال", "ok_oauth": False, "msg_oauth": "غیرفعال"}
        ok_204, msg_204, ok_oauth, msg_oauth = network_tester.test_connection_full(self.port, timeout=4.0)
        return {
            "running": True,
            "ok_204": ok_204,
            "msg_204": msg_204,
            "ok_oauth": ok_oauth,
            "msg_oauth": msg_oauth,
        }

    def launch_antigravity(self, with_proxy, cid, tun_mode):
        if with_proxy:
            start_res = self.start_core(cid, tun_mode)
            if not start_res.get("success"):
                return {
                    "success": False,
                    "message": start_res.get("message", "خطا در راه‌اندازی هسته پروکسی.")
                }

        app_p = self.settings.get("antigravity_path", "")
        if not app_p or not os.path.exists(app_p):
            detected = app_detector.find_default_antigravity()
            if detected and os.path.exists(detected):
                app_p = detected
                self.settings["antigravity_path"] = app_p
                config_store.save_settings(self.settings)

        if not app_p or not os.path.exists(app_p):
            browse_res = self.browse_antigravity_path()
            if browse_res.get("success"):
                app_p = browse_res["path"]
            else:
                return {
                    "success": False,
                    "error": "not_found",
                    "message": "فایل Antigravity.exe پیدا نشد. لطفاً دکمه 'تغییر مسیر' را بزنید."
                }

        ok, msg = app_launcher.launch_antigravity(
            app_p,
            with_proxy=with_proxy,
            proxy_port=self.port,
            enable_tun=bool(tun_mode),
            enable_system_proxy=self.settings.get("enable_system_proxy", True)
        )
        return {
            "success": ok,
            "message": msg
        }

    def browse_openbot_path(self):
        chosen = pick_file_win32(title="انتخاب فایل اجرایی OpenBot.exe")
        if chosen and os.path.exists(chosen):
            p = os.path.abspath(chosen)
            self.settings["openbot_path"] = p
            config_store.save_settings(self.settings)
            return {"success": True, "path": p}
        return {"success": False, "path": self.settings.get("openbot_path", "")}

    def launch_openbot(self, with_proxy, cid, tun_mode):
        if with_proxy:
            start_res = self.start_core(cid, tun_mode)
            if not start_res.get("success"):
                return {
                    "success": False,
                    "message": start_res.get("message", "خطا در راه‌اندازی هسته پروکسی.")
                }

        ob_p = self.settings.get("openbot_path", "")
        if not ob_p or not os.path.exists(ob_p):
            detected = app_detector.find_default_openbot()
            if detected and os.path.exists(detected):
                ob_p = detected
                self.settings["openbot_path"] = ob_p
                config_store.save_settings(self.settings)

        if not ob_p or not os.path.exists(ob_p):
            browse_res = self.browse_openbot_path()
            if browse_res.get("success"):
                ob_p = browse_res["path"]
            else:
                return {
                    "success": False,
                    "error": "not_found",
                    "message": "فایل OpenBot.exe پیدا نشد."
                }

        ok, msg = app_launcher.launch_antigravity(
            ob_p,
            with_proxy=with_proxy,
            proxy_port=self.port,
            enable_tun=bool(tun_mode),
            enable_system_proxy=self.settings.get("enable_system_proxy", True)
        )
        return {
            "success": ok,
            "message": msg
        }

    def launch_muse(self, with_proxy, cid, tun_mode):
        if with_proxy:
            start_res = self.start_core(cid, tun_mode)
            if not start_res.get("success"):
                return {
                    "success": False,
                    "message": start_res.get("message", "خطا در راه‌اندازی هسته پروکسی.")
                }
            if self.settings.get("enable_system_proxy", True):
                system_proxy.set_system_proxy(True, f"127.0.0.1:{self.port}")

        muse_id = app_detector.find_default_muse()
        if not muse_id:
            return {
                "success": False,
                "error": "not_found",
                "message": "برنامه Muse روی سیستم پیدا نشد."
            }

        try:
            import subprocess
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{muse_id}"],
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            if with_proxy and not self.settings.get("enable_system_proxy", True) and not bool(tun_mode):
                return {
                    "success": True,
                    "message": "Muse اجرا شد. برای عبور ترافیک برنامه‌های Store، System Proxy یا TUN را فعال کنید."
                }
            return {"success": True, "message": "Muse با موفقیت اجرا شد."}
        except Exception as e:
            return {"success": False, "message": f"خطا در اجرای Muse: {e}"}

    def add_node(self, *args, **kwargs):
        url = ""
        name = ""
        cid = None
        if len(args) == 3:
            cid, name, url = args
        elif len(args) == 2:
            if any(str(args[0]).lower().startswith(p) for p in ("vless://", "trojan://", "vmess://", "ss://")):
                url, name = args
            else:
                name, url = args
        elif len(args) == 1:
            url = args[0]
        else:
            url = kwargs.get("url", "")
            name = kwargs.get("name", "")
            cid = kwargs.get("cid", None)

        ok, res = config_store.add_config(url, name=name, cid=cid)
        if ok:
            self.settings = config_store.load_settings()
            return {
                "success": True,
                "config": res,
                "active_id": self.settings.get("active_config_id"),
                "configs": self.settings.get("configs", [])
            }
        return {"success": False, "error": str(res)}

    def delete_node(self, cid):
        ok, res = config_store.delete_config(cid)
        if ok:
            self.settings = config_store.load_settings()
            return {
                "success": True,
                "active_id": res,
                "configs": self.settings.get("configs", [])
            }
        return {"success": False, "error": str(res)}

    def import_from_clipboard(self):
        text = get_clipboard_text()
        if not text:
            return {"success": False, "error": "کلیپ‌بورد خالی است یا متن معتبری پیدا نشد."}
        return self.import_raw_text(text)

    def import_raw_text(self, text):
        count, added = config_store.import_bulk_configs(text)
        if count > 0:
            self.settings = config_store.load_settings()
            return {
                "success": True,
                "count": count,
                "active_id": self.settings.get("active_config_id"),
                "configs": self.settings.get("configs", [])
            }
        return {"success": False, "error": "هیچ کانفیگ معتبری (VLESS / VMess / Trojan / SS) در متن یافت نشد."}


__all__ = [
    "GatewayBridge",
    "get_clipboard_text",
    "read_clipboard_win32",
    "pick_file_win32",
]
