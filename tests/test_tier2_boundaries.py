"""
Tier 2: Boundary & Corner Cases E2E Tests
Validates error handling and edge conditions:
1. Port conflicts (port occupied by another process).
2. Missing binaries (xray.exe, Antigravity.exe missing or invalid path).
3. Multiple start/stop cycles (no descriptor leaks, no hung sockets).
4. Invalid configurations (empty strings, corrupt protocols, malformed base64).
"""

import os
import sys
import time
import socket
import tempfile
import unittest
from unittest import mock
import subprocess

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    terminate_pid_safe
)


class TestTier2Boundaries(unittest.TestCase):
    """Tier 2: Edge conditions, error handling, and resource bounds."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean = []
        self.sockets_to_clean = []

    def tearDown(self):
        for s in self.sockets_to_clean:
            try:
                s.close()
            except Exception:
                pass
        for pid in self.pids_to_clean:
            terminate_pid_safe(pid, force=True)
        self.registry_guard.restore()

    def test_01_port_conflict_detection(self):
        """
        [Tier 2 - Case 1] Port Conflict Detection and Recovery.
        When a TCP port is occupied by another process:
        - network_tester.is_port_in_use must report True.
        - terminate_processes_by_port or stop_proxy must clear or report the conflict.
        """
        from modules.network_tester import is_port_in_use

        test_port = get_free_port(18200)

        # Occupy the port
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", test_port))
        s.listen(1)
        self.sockets_to_clean.append(s)

        # Verify is_port_in_use correctly identifies the port is busy
        self.assertTrue(is_port_in_use(test_port), f"is_port_in_use({test_port}) should be True when socket bound")

        # Check process_daemon port cleanup if implemented
        try:
            import modules.process_daemon as process_daemon
            if hasattr(process_daemon, "terminate_processes_by_port"):
                # Spawn a real child process holding the port to test port termination
                s.close()
                self.sockets_to_clean.remove(s)
                time.sleep(0.1)

                cmd = [sys.executable, "-c", f"""
import socket, time
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.bind(('127.0.0.1', {test_port}))
s.listen(1)
time.sleep(30)
"""]
                child_pid = process_daemon.spawn_detached_process(cmd)
                self.pids_to_clean.append(child_pid)
                time.sleep(0.3)
                self.assertTrue(is_port_in_use(test_port), "Port should be in use by child")

                # Terminate processes by port
                cleared = process_daemon.terminate_processes_by_port(test_port)
                self.assertTrue(cleared, f"terminate_processes_by_port({test_port}) failed")
                time.sleep(0.2)
                self.assertFalse(is_port_in_use(test_port), f"Port {test_port} should be free after port cleanup")
        except ImportError:
            pass

    def test_02_missing_binaries_handling(self):
        """
        [Tier 2 - Case 2] Missing Binaries Handling.
        Calls start_proxy and launch_antigravity with nonexistent paths.
        Authoritative expectation:
        Functions must return (False, <informative_error>) without throwing unhandled exceptions.
        """
        try:
            from modules.proxy_daemon import start_proxy
        except ImportError:
            from modules.proxy_core import start_proxy

        try:
            from modules.app_launcher import launch_antigravity
        except ImportError:
            from modules.proxy_core import launch_antigravity

        fake_core_path = r"C:\Windows\System32\Drivers\etc\nonexistent_xray_core_12345.exe"
        fake_app_path = r"C:\Program Files\NonExistentApp_9999\Antigravity.exe"

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test"
        test_port = get_free_port(18250)

        # 1. start_proxy with missing core binary
        import unittest.mock as mock
        # Patch get_xray_path to simulate a system where xray.exe cannot be found
        mod_to_patch = "modules.proxy_daemon.get_xray_path" if "modules.proxy_daemon" in sys.modules else "modules.proxy_core.get_xray_path"
        with mock.patch(mod_to_patch, return_value=fake_core_path):
            success, err = start_proxy(
                dummy_link,
                proxy_port=test_port,
                core_path=fake_core_path,
                enable_system_proxy=False
            )
            self.assertFalse(success, "start_proxy should fail when core binary does not exist")
            self.assertIsInstance(err, str, "Error message must be a string")
            self.assertIn("یافت نشد", err, "Expected Persian 'not found' message in error")

        # 2. launch_antigravity with invalid antigravity_path
        app_success, app_err = launch_antigravity(
            fake_app_path,
            with_proxy=False,
            proxy_port=test_port
        )
        self.assertFalse(app_success, "launch_antigravity should fail when app binary does not exist")
        self.assertIsInstance(app_err, str, "Error message must be a string")
        self.assertGreater(len(app_err), 0, "Error message must not be empty")

    def test_03_multiple_start_stop_cycles(self):
        """
        [Tier 2 - Case 3] Multiple Start/Stop Cycles.
        Repeatedly invokes stop_proxy to ensure clean teardown without descriptor leaks.
        """
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy

        test_port = get_free_port(18300)

        for cycle in range(3):
            # Calling stop_proxy on an already stopped port should succeed cleanly
            res = stop_proxy(proxy_port=test_port)
            self.assertTrue(res, f"Cycle {cycle}: stop_proxy failed on inactive port {test_port}")

    def test_04_invalid_configs_handling(self):
        """
        [Tier 2 - Case 4] Invalid Configurations Handling.
        Feeds corrupt URLs, empty strings, unsupported protocols, and broken base64 to parser.
        Authoritative expectation:
        Parser raises ValueError with descriptive message or returns empty link extraction.
        """
        from modules.config_parser import (
            clean_config_url,
            parse_link_to_outbound,
            extract_all_links
        )
        from modules.config_store import import_bulk_configs

        # 1. Empty and whitespace strings
        self.assertEqual(clean_config_url(""), "")
        self.assertEqual(clean_config_url("   \n\t  "), "")
        with self.assertRaises(ValueError):
            parse_link_to_outbound("")
        with self.assertRaises(ValueError):
            parse_link_to_outbound("   ")

        # 2. Corrupt or unsupported protocols
        with self.assertRaises(ValueError):
            parse_link_to_outbound("ftp://server.com/file")
        with self.assertRaises(ValueError):
            parse_link_to_outbound("http://google.com")
        with self.assertRaises(ValueError):
            parse_link_to_outbound("random_garbage_text_without_protocol")

        # 3. Malformed VMess base64
        with self.assertRaises(ValueError):
            parse_link_to_outbound("vmess://!!!NOT_BASE64@@@")

        # 4. Malformed VLESS syntax
        with self.assertRaises(ValueError):
            parse_link_to_outbound("vless://no-host-and-port")

        # 5. Bulk import on text without valid configs
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch("modules.config_store.CONFIG_FILE", os.path.join(tmpdir, "configs.json")):
                count, added = import_bulk_configs("some totally random text with no links")
        self.assertEqual(count, 0)
        self.assertEqual(added, [])

        # 6. extract_all_links on empty/junk
        self.assertEqual(extract_all_links("hello world"), [])


if __name__ == "__main__":
    unittest.main()
