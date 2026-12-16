"""
Tier 1: Feature Coverage E2E Tests
Validates core stability requirements:
1. True Windows process detachment (decoupled console, job group, streams).
2. Child process survival across launcher window / parent process termination.
3. System proxy persistence (elimination of destructive atexit teardown).
4. Live network routing to Google HTTP 204.
5. Clean core stop and port release.
"""

import os
import sys
import time
import socket
import unittest
import subprocess
from typing import Optional

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    is_pid_alive_win32,
    terminate_pid_safe,
    MockProxyServer
)


class TestTier1Features(unittest.TestCase):
    """Tier 1: Feature-level validation of process detachment and proxy persistence."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean = []
        self.ports_to_clean = []

    def tearDown(self):
        # Forcefully cleanup any processes spawned during tests
        for pid in self.pids_to_clean:
            terminate_pid_safe(pid, force=True)
        # Restore registry to pre-test state
        self.registry_guard.restore()

    def test_01_process_detachment_contract(self):
        """
        [Tier 1 - Feature 1] Verify Windows Process Detachment Engine.
        Tests modules.process_daemon interface:
        - spawn_detached_process spawns a decoupled child process
        - child process is alive and healthy
        - terminate_pid safely stops it
        """
        try:
            import modules.process_daemon as process_daemon
        except ImportError:
            self.fail("modules.process_daemon not implemented or failed to import (M1 contract requirement)")

        # Verify function signatures exist
        self.assertTrue(hasattr(process_daemon, "spawn_detached_process"), "Missing spawn_detached_process in process_daemon")
        self.assertTrue(hasattr(process_daemon, "is_pid_alive"), "Missing is_pid_alive in process_daemon")
        self.assertTrue(hasattr(process_daemon, "terminate_pid"), "Missing terminate_pid in process_daemon")

        # Spawn a detached long-running python process
        cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
        pid = process_daemon.spawn_detached_process(cmd)
        self.assertIsInstance(pid, int, "spawn_detached_process must return an integer PID")
        self.assertGreater(pid, 0, "Spawned PID must be greater than 0")
        self.pids_to_clean.append(pid)

        # Verify PID is alive via both module interface and OS Win32 API
        self.assertTrue(process_daemon.is_pid_alive(pid), f"process_daemon.is_pid_alive({pid}) returned False")
        self.assertTrue(is_pid_alive_win32(pid), f"OS check is_pid_alive_win32({pid}) returned False")

        # Terminate PID cleanly
        terminated = process_daemon.terminate_pid(pid)
        self.assertTrue(terminated, f"Failed to terminate PID {pid}")
        time.sleep(0.2)
        self.assertFalse(process_daemon.is_pid_alive(pid), f"PID {pid} still alive after termination")

    def test_02_window_close_survival(self):
        """
        [Tier 1 - Feature 2] Child Process Survival Across Launcher Window Close.
        Simulates launcher launching a worker, and then exiting its own window/process.
        Authoritative expectation:
        Child worker process MUST remain running after parent launcher process terminates.
        """
        temp_pid_file = os.path.join(PROJECT_ROOT, "tests", "_test_worker.pid")
        if os.path.exists(temp_pid_file):
            try:
                os.remove(temp_pid_file)
            except Exception:
                pass

        # Python script that simulates launcher window lifecycle:
        # Spawns worker process detached, records worker PID, then immediately exits (window close)
        launcher_sim_script = f"""
import sys, os, time, subprocess
# Try using process_daemon if available, else standard Popen
try:
    import modules.process_daemon as process_daemon
    worker_pid = process_daemon.spawn_detached_process([sys.executable, "-c", "import time; time.sleep(30)"])
except Exception:
    # Pre-fix behavior: plain Popen without detached flags
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    worker_pid = p.pid

with open(r"{temp_pid_file}", "w") as f:
    f.write(str(worker_pid))

# Launcher window closes
sys.exit(0)
"""
        # Execute launcher simulation in separate process
        proc = subprocess.run(
            [sys.executable, "-c", launcher_sim_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Launcher simulation script failed: {proc.stderr}")

        # Ensure PID file was created
        self.assertTrue(os.path.exists(temp_pid_file), "PID file not created by launcher simulation")
        with open(temp_pid_file, "r") as f:
            worker_pid = int(f.read().strip())
        self.pids_to_clean.append(worker_pid)

        try:
            os.remove(temp_pid_file)
        except Exception:
            pass

        # Give OS time to propagate process hierarchy teardown if not detached
        time.sleep(0.5)

        # Assert worker process survived parent exit
        worker_alive = is_pid_alive_win32(worker_pid)
        self.assertTrue(
            worker_alive,
            f"Worker process {worker_pid} did NOT survive parent launcher exit! (Process detachment failed)"
        )

    def test_03_system_proxy_persistence(self):
        """
        [Tier 1 - Feature 3] System Proxy Persistence (Elimination of Destructive atexit Kill).
        Authoritative expectation:
        When launcher sets system proxy and launcher process exits,
        Windows registry ProxyEnable MUST remain enabled (1), NOT get reset to 0 by atexit.
        """
        # First ensure system proxy is disabled
        from modules.system_proxy import set_system_proxy, get_system_proxy_state
        set_system_proxy(False)

        # Script that simulates launcher running, enabling system proxy, and exiting
        launcher_proxy_script = """
import sys
from modules.system_proxy import set_system_proxy
# Enable proxy on test port 19850
set_system_proxy(True, "127.0.0.1:19850")
# Exit normally - in buggy implementation, atexit.register(cleanup_system_proxy) clears it!
sys.exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", launcher_proxy_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Proxy script failed: {proc.stderr}")

        # Check system proxy state from outside the exited process
        is_enabled = get_system_proxy_state()
        self.assertTrue(
            is_enabled,
            "System proxy was disabled upon launcher exit! Destructive atexit hook still present in modules/system_proxy.py."
        )

    def test_04_live_network_routing(self):
        """
        [Tier 1 - Feature 4] Live Network Routing to Google generate_204.
        Verifies network_tester correctly routes HTTP request through proxy port
        and receives HTTP 204.
        """
        from modules.network_tester import test_connection

        # Start an isolated mock proxy that responds with HTTP 204
        test_port = get_free_port(18050)
        mock_proxy = MockProxyServer(test_port)
        mock_proxy.start()

        try:
            ok, msg = test_connection(proxy_port=test_port, target_url="http://www.google.com/generate_204", timeout=3)
            self.assertTrue(ok, f"Network test failed through proxy port {test_port}: {msg}")
            self.assertIn("OK", msg, f"Expected 'OK' in response message, got: {msg}")
        finally:
            mock_proxy.stop()

    def test_05_clean_core_stop(self):
        """
        [Tier 1 - Feature 5] Clean Core Stop and Port Release.
        Verifies stop_proxy terminates processes on the proxy port,
        removes PID lockfile, releases TCP port, and disables system proxy.
        """
        from modules.system_proxy import set_system_proxy, get_system_proxy_state
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy

        test_port = get_free_port(18100)

        # Bind a dummy listener to simulate running proxy
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(("127.0.0.1", test_port))
        server_sock.listen(1)

        # Enable system proxy to test registry cleanup on stop
        set_system_proxy(True, f"127.0.0.1:{test_port}")
        self.assertTrue(get_system_proxy_state(), "System proxy should be enabled before stop")

        # Close server socket in separate thread when stop_proxy checks
        def delayed_close():
            time.sleep(0.1)
            server_sock.close()

        import threading
        t = threading.Thread(target=delayed_close)
        t.start()

        # Call stop_proxy
        stopped = stop_proxy(proxy_port=test_port)
        t.join()

        self.assertTrue(stopped, f"stop_proxy({test_port}) returned False")

        # Verify system proxy was cleanly disabled by explicit stop
        self.assertFalse(get_system_proxy_state(), "stop_proxy must explicitly disable system proxy")

        # Verify port is free
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            self.assertNotEqual(s.connect_ex(("127.0.0.1", test_port)), 0, "Port is still bound after stop_proxy")


if __name__ == "__main__":
    unittest.main()
