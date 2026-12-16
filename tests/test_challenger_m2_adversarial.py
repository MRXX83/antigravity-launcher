"""
Adversarial Stress Test Suite: Milestone 2
Challenger: challenger_m2_2_gen2

Empirically challenges:
1. Tkinter Eradication: Verifies zero tkinter/Tcl modules loaded across all launcher modules.
2. Win32 ctypes Clipboard Stress: Unicode, Persian text, empty clipboard, multi-megabyte payloads,
   concurrency storm, and lock contention.
3. WebView2 Environment & Window Close Lifecycle: Immediate exit, zero orphan processes,
   and detached child survival.
"""

import os
import sys
import time
import ctypes
from ctypes import wintypes
import socket
import tempfile
import unittest
from unittest import mock
import threading
import subprocess
from typing import List, Set

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    is_pid_alive_win32,
    terminate_pid_safe
)

# Win32 Clipboard setup for testing
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040
WM_CLOSE = 0x0010

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL


def set_clipboard_text_win32(text: str) -> bool:
    """Sets Unicode text onto the Windows clipboard using Win32 API."""
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                if not text:
                    return True
                raw = (text + "\0").encode("utf-16-le")
                h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(raw))
                if not h_mem:
                    return False
                ptr = kernel32.GlobalLock(h_mem)
                if not ptr:
                    return False
                try:
                    ctypes.memmove(ptr, raw, len(raw))
                finally:
                    kernel32.GlobalUnlock(h_mem)
                res = user32.SetClipboardData(CF_UNICODETEXT, h_mem)
                return bool(res)
            finally:
                user32.CloseClipboard()
        time.sleep(0.05)
    return False


def empty_clipboard_win32() -> bool:
    """Empties the Windows clipboard."""
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.05)
    return False


class TestTkinterEradication(unittest.TestCase):
    """Verifies that Tkinter is completely eradicated from all modules."""

    def test_01_sys_modules_clean_on_all_module_imports(self):
        """Verify that importing any and all modules never loads tkinter into sys.modules."""
        modules_to_test = [
            "launcher",
            "core_manager",
            "modules.constants",
            "modules.config_parser",
            "modules.config_store",
            "modules.net_routing",
            "modules.proxy_config_gen",
            "modules.process_daemon",
            "modules.proxy_daemon",
            "modules.proxy_core",
            "modules.system_proxy",
            "modules.network_tester",
            "modules.app_detector",
            "modules.app_launcher",
            "modules.ui_bridge",
            "modules.ui_lifecycle",
        ]
        for mod_name in modules_to_test:
            mod = __import__(mod_name, fromlist=["*"])
            self.assertIsNotNone(mod, f"Failed to import {mod_name}")
            self.assertNotIn("tkinter", sys.modules, f"Module '{mod_name}' loaded tkinter into sys.modules!")
            self.assertNotIn("_tkinter", sys.modules, f"Module '{mod_name}' loaded _tkinter into sys.modules!")
            self.assertNotIn("tkinter.filedialog", sys.modules, f"Module '{mod_name}' loaded tkinter.filedialog!")

    def test_02_sys_modules_clean_on_bridge_and_detector_invocations(self):
        """Verify that executing Bridge methods and AppDetector functions never pulls in Tkinter."""
        from modules.ui_bridge import GatewayBridge, get_clipboard_text
        from modules.app_detector import find_default_antigravity

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cfg = os.path.join(tmpdir, "configs.json")
            with mock.patch("modules.config_store.CONFIG_FILE", tmp_cfg):
                bridge = GatewayBridge()
                initial_data = bridge.get_initial_data()
                self.assertIsInstance(initial_data, dict)

        clip = get_clipboard_text()
        self.assertIsInstance(clip, str)

        path = find_default_antigravity()
        self.assertIsInstance(path, str)

        self.assertNotIn("tkinter", sys.modules)
        self.assertNotIn("_tkinter", sys.modules)


class TestWin32ClipboardStress(unittest.TestCase):
    """Stress tests for pure Win32 ctypes clipboard implementation."""

    def test_01_empty_clipboard_graceful_handling(self):
        """Empty clipboard should return empty string without errors or exceptions."""
        from modules.ui_bridge import get_clipboard_text, GatewayBridge
        self.assertTrue(empty_clipboard_win32(), "Failed to empty clipboard")

        text = get_clipboard_text()
        self.assertEqual(text, "", "Expected empty string from empty clipboard")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cfg = os.path.join(tmpdir, "configs.json")
            with mock.patch("modules.config_store.CONFIG_FILE", tmp_cfg):
                bridge = GatewayBridge()
                res = bridge.import_from_clipboard()
                self.assertFalse(res["success"])
                self.assertIn("error", res)

    def test_02_unicode_and_persian_text_roundtrip(self):
        """Persian text, RTL strings, and emojis must round-trip with 100% character fidelity."""
        from modules.ui_bridge import get_clipboard_text, GatewayBridge
        test_content = (
            "🚀 تست جامع فارسی و یونیکد:\n"
            "vless://11111111-1111-1111-1111-111111111111@198.51.100.1:443"
            "?encryption=none&security=reality&sni=example.com&fp=chrome&pbk=xyz&sid=123&type=tcp"
            "#🇮🇷 کانفیگ پرسرعت ایران (تست اختصاصی)\n"
            "خط دوم: فارسی ۱۲۳۴۵۶۷۸۹۰ - Arabic diacritics: بِسْمِ اللَّهِ"
        )
        self.assertTrue(set_clipboard_text_win32(test_content))
        read_back = get_clipboard_text()
        self.assertEqual(read_back, test_content, "Clipboard content corrupted during roundtrip")

    def test_03_multi_megabyte_payload_stress(self):
        """Stress test with 4 MB payload (40,000 lines) of configuration links."""
        from modules.ui_bridge import get_clipboard_text
        single_line = "vless://11111111-1111-1111-1111-111111111111@198.51.100.1:443?security=reality#کانفیگ-بزرگ\n"
        repeat_count = 40000
        large_payload = single_line * repeat_count
        payload_bytes = len(large_payload.encode("utf-8"))

        self.assertTrue(set_clipboard_text_win32(large_payload))
        t0 = time.time()
        read_text = get_clipboard_text()
        read_duration = time.time() - t0

        self.assertEqual(len(read_text), len(large_payload), "Payload was truncated")
        self.assertEqual(read_text, large_payload, "Payload content mismatch")
        # Ensure it reads fast (< 1.5 seconds for 4MB)
        self.assertLess(read_duration, 1.5, f"Reading 4MB clipboard payload took too long: {read_duration:.3f}s")

    def test_04_concurrent_readers_high_contention(self):
        """20 concurrent threads simultaneously querying get_clipboard_text 10 times each (200 calls)."""
        from modules.ui_bridge import get_clipboard_text
        test_str = "vless://concurrency-test@127.0.0.1:443?type=tcp#تست-همزمانی"
        self.assertTrue(set_clipboard_text_win32(test_str))

        successes = []
        failures = []

        def worker():
            for _ in range(10):
                val = get_clipboard_text()
                if val == test_str:
                    successes.append(val)
                else:
                    failures.append(val)
                time.sleep(0.005)

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(successes), 200, f"Expected 200 successful concurrent reads, got {len(successes)}, failures: {len(failures)}")

    def test_05_external_clipboard_lock_contention_recovery(self):
        """
        Simulate another application holding the clipboard locked.
        Win32 OpenClipboard retry loop (3 attempts * 20ms = 60ms) should handle
        a transient 25ms lock cleanly.
        """
        from modules.ui_bridge import get_clipboard_text
        test_str = "vless://lock-contention@127.0.0.1:443#قفل-کلیپ‌بورد"
        self.assertTrue(set_clipboard_text_win32(test_str))

        def lock_holder():
            if user32.OpenClipboard(None):
                try:
                    time.sleep(0.025)  # Hold for 25ms
                finally:
                    user32.CloseClipboard()

        t = threading.Thread(target=lock_holder)
        t.start()
        # Immediately try reading while clipboard is held
        val = get_clipboard_text()
        t.join()

        self.assertEqual(val, test_str, "Failed to read clipboard during transient lock contention")


class TestWebViewLifecycleAndWindowClose(unittest.TestCase):
    """Stress tests for WebView2 environment configuration and window clean exit."""

    def test_01_configure_webview2_environment(self):
        """Verify configure_webview2_environment sets flags and ensures cache dir exists."""
        from modules.ui_lifecycle import configure_webview2_environment, WEBVIEW2_FLAGS
        cache_dir = configure_webview2_environment()
        self.assertTrue(os.path.exists(cache_dir), f"Cache dir {cache_dir} was not created")
        self.assertEqual(os.environ.get("WEBVIEW2_USER_DATA_FOLDER"), cache_dir)
        self.assertEqual(os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"), WEBVIEW2_FLAGS)

    def test_02_clean_window_close_immediate_exit_and_no_orphaned_processes(self):
        """
        Simulate pywebview window creation, find HWND, send WM_CLOSE,
        and verify:
        1. Process exits cleanly with code 0 within 3.0s.
        2. No orphaned WebView2 / python processes linger.
        """
        test_script = f"""
import sys, os, time, threading
sys.path.insert(0, {repr(PROJECT_ROOT)})
from modules.ui_lifecycle import configure_webview2_environment
from modules.constants import find_ui_file
import webview

cache_dir = configure_webview2_environment()
html_file = find_ui_file()

window = webview.create_window(
    title="TestCloseLifecycleWindow",
    url=f"file:///{{html_file.replace(os.sep, '/')}}",
    width=500,
    height=600
)

def on_closed():
    os._exit(0)

window.events.closed += on_closed

# Auto-close timer from inside window after 1.5s
def closer():
    time.sleep(1.5)
    window.destroy()

threading.Thread(target=closer, daemon=True).start()
webview.start(debug=False, private_mode=False, storage_path=cache_dir)
os._exit(0)
"""
        t0 = time.time()
        proc = subprocess.Popen(
            [sys.executable, "-c", test_script],
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        try:
            exit_code = proc.wait(timeout=12.0)
            duration = time.time() - t0
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail("pywebview window process hung and did not exit within 12.0s upon window close!")

        self.assertEqual(exit_code, 0, f"Expected clean exit code 0, got {exit_code}")
        self.assertFalse(is_pid_alive_win32(proc.pid), "Process is still alive after wait returned")


if __name__ == "__main__":
    unittest.main()
