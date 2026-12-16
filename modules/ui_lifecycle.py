"""
UI Lifecycle & Window Management (modules/ui_lifecycle.py)
Configures WebView2 environment flags, initializes PyWebView,
and ensures immediate, clean process termination upon window close.
"""

import os
import sys
import subprocess
import webbrowser
from typing import Optional
from .constants import (
    find_ui_file,
    find_icon_file,
    WEBVIEW_CACHE_DIR,
)

WEBVIEW2_FLAGS = (
    "--disable-features=EdgeSmartScreen,msEdgeTelemetry,msEdgeSmartScreen,Translate,Autofill,AudioServiceOutOfProcess,OptimizationHints,MediaRouter,ElasticOverscroll,SmartScreenPBuffer "
    "--disable-background-networking "
    "--disable-component-update "
    "--disable-domain-reliability "
    "--disable-sync "
    "--disable-extensions "
    "--no-default-browser-check "
    "--no-first-run "
    "--disable-hang-monitor "
    "--disable-ipc-flooding-protection "
    "--disable-renderer-backgrounding "
    "--dns-prefetch-disable "
    "--disable-client-side-phishing-detection "
    "--safebrowsing-disable-auto-update "
    "--safebrowsing-disable-download-protection "
    '--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost" '
    "--process-per-site"
)


def configure_webview2_environment() -> str:
    """Configures high-performance lightweight flags and dedicated cache dir for Edge WebView2."""
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = WEBVIEW2_FLAGS
    cache_dir = WEBVIEW_CACHE_DIR
    os.makedirs(cache_dir, exist_ok=True)
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = cache_dir
    return cache_dir


def _apply_win32_icon(window_title: str, icon_path: str) -> None:
    """
    Sets application icon directly on the native Win32 window (WM_SETICON).
    Guarantees the custom icon is displayed on the title bar and taskbar
    even when running under python.exe or WebView2.
    """
    if not icon_path or not os.path.exists(icon_path):
        return
    try:
        import ctypes
        import time

        user32 = ctypes.windll.user32
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        LR_DEFAULTSIZE = 0x00000040

        h_icon = user32.LoadImageW(
            0, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        if not h_icon:
            return

        for _ in range(20):
            time.sleep(0.15)
            hwnd = user32.FindWindowW(None, window_title)
            if hwnd:
                user32.PostMessageW(hwnd, WM_SETICON, ICON_SMALL, h_icon)
                user32.PostMessageW(hwnd, WM_SETICON, ICON_BIG, h_icon)
                break
    except Exception:
        pass


def run_window(bridge, title: str = "Antigravity Gateway & Launcher") -> None:
    """
    Launches PyWebView window with GatewayBridge IPC, registers clean exit handler,
    sets custom application icon, and terminates safely without CLR/COM thread deadlock.
    """
    cache_dir = configure_webview2_environment()
    html_file = find_ui_file()
    icon_file = find_icon_file()

    # Launch native Win32 icon applicator in background thread
    import threading
    t_icon = threading.Thread(
        target=_apply_win32_icon,
        args=(title, icon_file),
        daemon=True
    )
    t_icon.start()

    try:
        html_content = ""
        if os.path.exists(html_file):
            with open(html_file, "r", encoding="utf-8") as f:
                html_content = f.read()

        import webview
        window = webview.create_window(
            title=title,
            html=html_content if html_content else None,
            url=None if html_content else f"file:///{html_file.replace(os.sep, '/')}",
            js_api=bridge,
            width=840,
            height=540,
            min_size=(760, 480),
            resizable=True,
            frameless=False,
            easy_drag=False
        )
        bridge._window = window

        def on_closed():
            """Clean exit hook: forces immediate process exit to prevent Edge WebView2 thread deadlocks."""
            os._exit(0)

        window.events.closed += on_closed

        webview.start(
            debug=False,
            private_mode=False,
            storage_path=cache_dir,
            icon=icon_file if (icon_file and os.path.exists(icon_file)) else None
        )
        # Failsafe if webview.start exits normally without closed event
        os._exit(0)

    except Exception as e:
        print(f"pywebview failed: {e}. Opening in application mode...")
        import shlex
        cmd_app = [
            "msedge.exe",
            f"--app=file:///{html_file.replace(os.sep, '/')}",
            "--window-size=840,540",
            *shlex.split(WEBVIEW2_FLAGS),
        ]
        try:
            subprocess.Popen(cmd_app)
        except Exception:
            webbrowser.open(f"file:///{html_file.replace(os.sep, '/')}")


__all__ = [
    "configure_webview2_environment",
    "run_window",
    "WEBVIEW2_FLAGS",
]
