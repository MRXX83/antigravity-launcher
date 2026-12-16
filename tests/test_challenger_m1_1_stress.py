"""
Adversarial Stress Test Suite: Milestone 1
Challenger: challenger_m1_1_gen2

Empirically challenges:
1. Process detachment under simulated parent abrupt exit (os._exit(0) and taskkill /F).
2. Port unbinding, orphaned listener termination, and corrupt PID file recovery.
3. Windows Registry ProxyEnable persistence across abnormal process terminations.
"""

import os
import sys
import time
import json
import socket
import winreg
import unittest
import threading
import subprocess
from typing import List

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    is_pid_alive_win32,
    terminate_pid_safe
)

import modules.process_daemon as process_daemon
import modules.system_proxy as system_proxy
import modules.proxy_core as proxy_core
import modules.proxy_daemon as proxy_daemon


class TestChallengerM1Stress(unittest.TestCase):
    """Empirical Stress Tests for Milestone 1 contracts."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean: List[int] = []
        self.ports_to_clean: List[int] = []
        self.files_to_clean: List[str] = []

    def tearDown(self):
        # Clean up temporary files
        for f in self.files_to_clean:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass

        # Terminate any lingering test processes
        for pid in self.pids_to_clean:
            process_daemon.terminate_pid(pid, force=True)

        # Release ports
        for port in self.ports_to_clean:
            process_daemon.terminate_processes_by_port(port)

        # Restore registry
        self.registry_guard.restore()

    # =========================================================================
    # 1. PROCESS DETACHMENT UNDER HOSTILE PARENT TERMINATION
    # =========================================================================

    def test_01_detachment_under_parent_os_exit(self):
        """
        Verify that a child spawned by spawn_detached_process survives when the
        parent process terminates abruptly via os._exit(0) without running any
        Python atexit handlers or standard cleanup.
        """
        temp_pid_file = os.path.join(PROJECT_ROOT, "tests", "_test_m1_os_exit.pid")
        self.files_to_clean.append(temp_pid_file)

        parent_script = f"""
import sys, os, time
import modules.process_daemon as process_daemon

child_cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
child_pid = process_daemon.spawn_detached_process(child_cmd)

with open(r"{temp_pid_file}", "w") as f:
    f.write(str(child_pid))

# Abrupt exit without standard cleanup or atexit
os._exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", parent_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Parent script failed: {proc.stderr}")
        self.assertTrue(os.path.exists(temp_pid_file), "PID file was not written")

        with open(temp_pid_file, "r") as f:
            child_pid = int(f.read().strip())
        self.pids_to_clean.append(child_pid)

        # Allow OS hierarchy to update
        time.sleep(0.3)

        # Child process MUST survive parent os._exit(0)
        self.assertTrue(
            process_daemon.is_pid_alive(child_pid),
            f"Child PID {child_pid} died when parent abruptly called os._exit(0)"
        )
        self.assertTrue(
            is_pid_alive_win32(child_pid),
            f"Child PID {child_pid} not alive via Win32 API"
        )

    def test_02_detachment_under_parent_taskkill_force(self):
        """
        Verify that a child process survives when the parent process is forcibly
        terminated externally by the OS kernel using taskkill /F /PID.
        """
        sync_file = os.path.join(PROJECT_ROOT, "tests", "_test_m1_tk_sync.json")
        self.files_to_clean.append(sync_file)

        parent_script = f"""
import sys, os, time, json
import modules.process_daemon as process_daemon

child_cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
child_pid = process_daemon.spawn_detached_process(child_cmd)

data = {{"parent_pid": os.getpid(), "child_pid": child_pid}}
with open(r"{sync_file}", "w") as f:
    json.dump(data, f)

# Keep parent alive waiting for external taskkill
time.sleep(30)
"""
        parent_proc = subprocess.Popen(
            [sys.executable, "-c", parent_script],
            cwd=PROJECT_ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.pids_to_clean.append(parent_proc.pid)

        # Wait for sync file
        child_pid = None
        for _ in range(30):
            if os.path.exists(sync_file):
                try:
                    with open(sync_file, "r") as f:
                        info = json.load(f)
                        child_pid = info["child_pid"]
                        break
                except Exception:
                    pass
            time.sleep(0.1)

        self.assertIsNotNone(child_pid, "Failed to read child PID from sync file")
        self.pids_to_clean.append(child_pid)

        # Verify both are alive initially
        self.assertTrue(is_pid_alive_win32(parent_proc.pid), "Parent should be alive")
        self.assertTrue(is_pid_alive_win32(child_pid), "Child should be alive")

        # Forcibly kill parent with taskkill /F
        subprocess.run(
            ["taskkill", "/F", "/PID", str(parent_proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        time.sleep(0.3)

        # Verify parent is dead
        self.assertFalse(is_pid_alive_win32(parent_proc.pid), "Parent should be dead after taskkill")

        # Verify child SURVIVED parent taskkill
        self.assertTrue(
            process_daemon.is_pid_alive(child_pid),
            f"Child PID {child_pid} died when parent was forcibly killed with taskkill /F!"
        )

    def test_03_multi_process_tree_detachment(self):
        """
        Verify that multiple detached children (simulating Xray daemon + Antigravity IDE)
        both survive when the parent launcher is terminated.
        """
        tree_sync_file = os.path.join(PROJECT_ROOT, "tests", "_test_tree_sync.json")
        self.files_to_clean.append(tree_sync_file)

        parent_script = f"""
import sys, os, time, json
import modules.process_daemon as process_daemon

proxy_pid = process_daemon.spawn_detached_process([sys.executable, "-c", "import time; time.sleep(30)"])
ag_pid = process_daemon.spawn_detached_process([sys.executable, "-c", "import time; time.sleep(30)"])

with open(r"{tree_sync_file}", "w") as f:
    json.dump({{"proxy_pid": proxy_pid, "ag_pid": ag_pid}}, f)

os._exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", parent_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Parent script failed: {proc.stderr}")

        with open(tree_sync_file, "r") as f:
            pids = json.load(f)

        proxy_pid = pids["proxy_pid"]
        ag_pid = pids["ag_pid"]
        self.pids_to_clean.extend([proxy_pid, ag_pid])

        time.sleep(0.3)
        self.assertTrue(process_daemon.is_pid_alive(proxy_pid), "Proxy process died after parent exit")
        self.assertTrue(process_daemon.is_pid_alive(ag_pid), "Antigravity process died after parent exit")

    # =========================================================================
    # 2. PORT UNBINDING & CLEANUP WHEN STOPPING CORES
    # =========================================================================

    def test_04_port_cleanup_both_ports(self):
        """
        Verify that stop_proxy releases BOTH the main HTTP proxy port and the SOCKS port (port + 1).
        """
        test_port = get_free_port(19100)
        socks_port = test_port + 1
        self.ports_to_clean.extend([test_port, socks_port])

        code1 = f"from tests.conftest_base import MockProxyServer; import time; s = MockProxyServer({test_port}); s.start(); time.sleep(30); s.stop()"
        code2 = f"from tests.conftest_base import MockProxyServer; import time; s = MockProxyServer({socks_port}); s.start(); time.sleep(30); s.stop()"
        cmd1 = [sys.executable, "-c", code1]
        cmd2 = [sys.executable, "-c", code2]
        pid1 = process_daemon.spawn_detached_process(cmd1)
        pid2 = process_daemon.spawn_detached_process(cmd2)
        self.pids_to_clean.extend([pid1, pid2])

        # Wait for both ports to open
        deadline = time.time() + 8.0
        while time.time() < deadline:
            if process_daemon.is_port_in_use(test_port) and process_daemon.is_port_in_use(socks_port):
                break
            time.sleep(0.1)

        self.assertTrue(process_daemon.is_port_in_use(test_port), f"Port {test_port} not listening")
        self.assertTrue(process_daemon.is_port_in_use(socks_port), f"SOCKS Port {socks_port} not listening")

        # Call stop_proxy
        stopped = proxy_daemon.stop_proxy(proxy_port=test_port)
        self.assertTrue(stopped, "stop_proxy returned False")

        # Verify BOTH ports are released
        self.assertFalse(process_daemon.is_port_in_use(test_port), f"HTTP Port {test_port} still in use")
        self.assertFalse(process_daemon.is_port_in_use(socks_port), f"SOCKS Port {socks_port} still in use")

    def test_05_port_cleanup_with_corrupt_pid_file(self):
        """
        Verify that stop_proxy successfully releases ports even if PID_FILE contains
        corrupt, empty, or non-existent PID data.
        """
        test_port = get_free_port(19200)
        self.ports_to_clean.append(test_port)

        # Corrupt the PID_FILE
        pid_file = proxy_daemon.PID_FILE
        self.files_to_clean.append(pid_file)
        with open(pid_file, "w", encoding="utf-8") as f:
            f.write("CORRUPT_INVALID_PID_999999999\n")

        code = f"from tests.conftest_base import MockProxyServer; import time; s = MockProxyServer({test_port}); s.start(); time.sleep(30); s.stop()"
        cmd = [sys.executable, "-c", code]
        pid = process_daemon.spawn_detached_process(cmd)
        self.pids_to_clean.append(pid)

        # Wait for port
        deadline = time.time() + 8.0
        while time.time() < deadline:
            if process_daemon.is_port_in_use(test_port):
                break
            time.sleep(0.1)
        self.assertTrue(process_daemon.is_port_in_use(test_port), f"Port {test_port} did not start listening")

        # stop_proxy must not crash on corrupt PID file, and must clean port
        stopped = proxy_daemon.stop_proxy(proxy_port=test_port)
        self.assertTrue(stopped, "stop_proxy failed with corrupt PID file")
        self.assertFalse(process_daemon.is_port_in_use(test_port), "Port was not released")
        self.assertFalse(os.path.exists(pid_file), "Corrupt PID file was not cleaned up")

    def test_06_alien_process_eviction(self):
        """
        Verify terminate_processes_by_port reliably evicts any alien process listening on a port.
        """
        test_port = get_free_port(19300)
        self.ports_to_clean.append(test_port)

        code = f"from tests.conftest_base import MockProxyServer; import time; s = MockProxyServer({test_port}); s.start(); time.sleep(30); s.stop()"
        cmd = [sys.executable, "-c", code]
        alien_pid = process_daemon.spawn_detached_process(cmd)
        self.pids_to_clean.append(alien_pid)

        # Ensure alien process is listening
        deadline = time.time() + 8.0
        while time.time() < deadline:
            if process_daemon.is_port_in_use(test_port):
                break
            time.sleep(0.1)

        self.assertTrue(process_daemon.is_port_in_use(test_port), f"Alien process did not bind port {test_port}")

        # Evict alien process
        released = process_daemon.terminate_processes_by_port(test_port)
        self.assertTrue(released, f"terminate_processes_by_port({test_port}) failed")
        self.assertFalse(process_daemon.is_port_in_use(test_port), "Port still in use after eviction")
        self.assertFalse(process_daemon.is_pid_alive(alien_pid), "Alien process should be terminated")

    def test_07_rapid_port_rebinding(self):
        """
        Verify that a port can be rapidly bound, terminated, and immediately re-bound
        5 consecutive times without WSAEADDRINUSE errors.
        """
        test_port = get_free_port(19400)
        self.ports_to_clean.append(test_port)

        for iteration in range(1, 6):
            code = f"from tests.conftest_base import MockProxyServer; import time; s = MockProxyServer({test_port}); s.start(); time.sleep(30); s.stop()"
            cmd = [sys.executable, "-c", code]
            pid = process_daemon.spawn_detached_process(cmd)
            self.pids_to_clean.append(pid)

            # Wait for port to open
            opened = False
            for _ in range(50):
                if process_daemon.is_port_in_use(test_port):
                    opened = True
                    break
                time.sleep(0.1)
            self.assertTrue(opened, f"Iteration {iteration}: port not opened")

            # Terminate and release
            released = process_daemon.terminate_processes_by_port(test_port)
            self.assertTrue(released, f"Iteration {iteration}: terminate_processes_by_port failed")
            self.assertFalse(process_daemon.is_port_in_use(test_port), f"Iteration {iteration}: port still in use")

            # Verify immediate socket bind in test process with SO_REUSEADDR
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", test_port))
                s.listen(1)
            finally:
                s.close()

    # =========================================================================
    # 3. WINDOWS REGISTRY PROXYENABLE PERSISTENCE
    # =========================================================================

    def test_08_registry_persistence_under_parent_os_exit(self):
        """
        Verify that when a process enables system proxy via set_system_proxy(True)
        and then calls os._exit(0), the Windows registry ProxyEnable value remains 1.
        """
        test_port = 19550
        system_proxy.set_system_proxy(False)
        self.assertFalse(system_proxy.get_system_proxy_state())

        script = f"""
import sys, os
import modules.system_proxy as system_proxy

system_proxy.set_system_proxy(True, "127.0.0.1:{test_port}")
os._exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Script failed: {proc.stderr}")

        # Check registry state from outside
        self.assertTrue(
            system_proxy.get_system_proxy_state(),
            "ProxyEnable did not persist in Windows Registry after os._exit(0)!"
        )
        details = system_proxy.get_system_proxy_details()
        self.assertTrue(details["enabled"])
        self.assertIn(str(test_port), details["server"])

    def test_09_registry_persistence_under_parent_taskkill_force(self):
        """
        Verify that when a process sets system proxy and is abruptly killed with
        taskkill /F, the Windows registry ProxyEnable value remains 1 (flush durability).
        """
        test_port = 19560
        system_proxy.set_system_proxy(False)
        self.assertFalse(system_proxy.get_system_proxy_state())

        ready_file = os.path.join(PROJECT_ROOT, "tests", "_test_reg_tk_ready.tmp")
        self.files_to_clean.append(ready_file)

        script = f"""
import sys, os, time
import modules.system_proxy as system_proxy

system_proxy.set_system_proxy(True, "127.0.0.1:{test_port}")

with open(r"{ready_file}", "w") as f:
    f.write(str(os.getpid()))

time.sleep(30)
"""
        proc = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.pids_to_clean.append(proc.pid)

        # Wait until script writes ready file
        for _ in range(30):
            if os.path.exists(ready_file):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(ready_file), "Script did not complete registry write")

        # Forcibly taskkill the process while it is running
        subprocess.run(
            ["taskkill", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        time.sleep(0.3)

        # Verify process is dead
        self.assertFalse(is_pid_alive_win32(proc.pid), "Process should be dead")

        # Registry ProxyEnable must remain 1
        self.assertTrue(
            system_proxy.get_system_proxy_state(),
            "ProxyEnable was lost or corrupted after parent taskkill /F!"
        )

    def test_10_registry_explicit_cleanup_contract(self):
        """
        Verify that ONLY explicit calls to disable_system_proxy() or stop_proxy()
        turn ProxyEnable to 0, and that no implicit / accidental reset occurs.
        """
        system_proxy.set_system_proxy(True, "127.0.0.1:19570")
        self.assertTrue(system_proxy.get_system_proxy_state())

        # Calling cleanup_system_proxy explicitly should disable it
        system_proxy.cleanup_system_proxy()
        self.assertFalse(system_proxy.get_system_proxy_state())

        # Re-enable
        system_proxy.set_system_proxy(True, "127.0.0.1:19570")
        self.assertTrue(system_proxy.get_system_proxy_state())

        # Calling disable_system_proxy explicitly should disable it
        system_proxy.disable_system_proxy()
        self.assertFalse(system_proxy.get_system_proxy_state())


if __name__ == "__main__":
    unittest.main()
