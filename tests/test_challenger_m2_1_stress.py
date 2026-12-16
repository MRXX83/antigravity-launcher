"""
Adversarial Stress Test Suite: Milestone 2 Modularization & Challenger M1 Hardening
Challenger: challenger_m2_1_gen2

Empirically challenges:
1. Concurrency Stress: Multi-threaded race torture on _core_lock = threading.RLock()
   in modules.proxy_core (simultaneous start_proxy / stop_proxy hammering).
2. Port Hijacking Stress: Alien processes holding port 10850 in CLOSE_WAIT and NONE states;
   verification that terminate_processes_by_port() evicts them without status filtering.
3. Rapid Sequential Cycles: 10 rapid start/stop cycles with real Xray core, testing port
   unbinding resilience and elimination of false-negative timeout failures.
4. Modular Purity & Interface Compliance: 14 modules import hygiene, zero Tkinter imports,
   thin launcher.py line count, and core_manager facade backward compatibility.
"""

import os
import sys
import time
import socket
import unittest
import threading
import subprocess
from typing import List, Optional

# Ensure project root in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    is_pid_alive_win32,
    terminate_pid_safe
)

import modules.process_daemon as process_daemon
import modules.proxy_core as proxy_core
import modules.proxy_daemon as proxy_daemon
import modules.system_proxy as system_proxy
import modules.constants as constants


class TestChallengerM2Stress(unittest.TestCase):
    """Adversarial stress test suite for Milestone 2 modularization and M1 hardening."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean: List[int] = []
        self.ports_to_clean: List[int] = []
        self.temp_files_to_clean: List[str] = []

    def tearDown(self):
        # 1. Clean up temporary files
        for f in self.temp_files_to_clean:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass

        # 2. Terminate tracked PIDs
        for pid in self.pids_to_clean:
            try:
                process_daemon.terminate_pid(pid, force=True)
            except Exception:
                pass

        # 3. Clean up ports
        for port in self.ports_to_clean:
            try:
                process_daemon.terminate_processes_by_port(port)
            except Exception:
                pass

        # 4. Restore registry
        self.registry_guard.restore()

    # =========================================================================
    # 1. CONCURRENCY STRESS: _core_lock = threading.RLock()
    # =========================================================================

    def test_01_concurrent_hammering_core_lock(self):
        """
        [Adversarial 1.1] Concurrency Torture: Hammering _core_lock with 12 simultaneous
        threads executing interleaved start_proxy() and stop_proxy() calls.

        Empirically verifies:
        - _core_lock (RLock) provides mutual exclusion and prevents deadlocks.
        - Re-entrancy of start_proxy() calling stop_proxy() executes without self-deadlock.
        - No unhandled thread race exceptions occur.
        - Final state recovery: stop_proxy() restores port release and clean process state.
        """
        xray_path = proxy_core.get_xray_path()
        if not xray_path or not os.path.exists(xray_path):
            self.skipTest(f"xray.exe not found at {xray_path}")

        test_port = get_free_port(19300)
        self.ports_to_clean.append(test_port)
        self.ports_to_clean.append(test_port + 1)

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test_concurrency"
        barrier = threading.Barrier(12)
        errors = []
        operations_completed = []

        def worker_start(worker_id: int):
            try:
                barrier.wait(timeout=10)
                success, msg = proxy_core.start_proxy(
                    link_url=dummy_link,
                    proxy_port=test_port,
                    core_path=xray_path,
                    enable_system_proxy=False
                )
                operations_completed.append((f"start_{worker_id}", success, msg))
            except Exception as e:
                errors.append(f"worker_start_{worker_id} exception: {type(e).__name__}: {e}")

        def worker_stop(worker_id: int):
            try:
                barrier.wait(timeout=10)
                stopped = proxy_core.stop_proxy(proxy_port=test_port)
                operations_completed.append((f"stop_{worker_id}", stopped))
            except Exception as e:
                errors.append(f"worker_stop_{worker_id} exception: {type(e).__name__}: {e}")

        threads = []
        for i in range(6):
            t_start = threading.Thread(target=worker_start, args=(i,))
            t_stop = threading.Thread(target=worker_stop, args=(i,))
            threads.extend([t_start, t_stop])

        t0 = time.time()
        for t in threads:
            t.start()

        for t in threads:
            t.join(timeout=30)
            self.assertFalse(t.is_alive(), "Worker thread deadlocked during concurrent execution!")

        elapsed = time.time() - t0

        # Assert no unexpected crashes/unhandled exceptions occurred
        self.assertEqual(errors, [], f"Encountered unexpected exceptions during concurrent operations: {errors}")
        self.assertEqual(len(operations_completed), 12, f"Expected 12 completed operations, got {len(operations_completed)}")

        # Perform final cleanup and verify port is free
        final_stopped = proxy_core.stop_proxy(proxy_port=test_port)
        self.assertTrue(final_stopped, "Final stop_proxy failed to restore clean state")
        self.assertFalse(process_daemon.is_port_in_use(test_port), f"Port {test_port} still in use after test")
        self.assertFalse(process_daemon.is_port_in_use(test_port + 1), f"SOCKS port {test_port + 1} still in use after test")

    # =========================================================================
    # 2. PORT HIJACKING STRESS: ALIEN PROCESS IN CLOSE_WAIT & NONE
    # =========================================================================

    def test_02_alien_process_eviction_close_wait_state(self):
        """
        [Adversarial 2.1] Alien Process Eviction: Port holding in CLOSE_WAIT state.

        Windows behavior:
        When a client initiates socket closure on an established TCP connection,
        the local server socket enters CLOSE_WAIT until the server process closes it.
        If a rogue process leaves the socket open in CLOSE_WAIT, the port cannot be bound.
        The old terminate_processes_by_port checked `status == LISTEN`, which failed to evict it.

        Empirically verifies:
        - An alien child process is spawned holding port 10850 in CLOSE_WAIT state.
        - terminate_processes_by_port(10850) correctly detects and evicts the rogue PID.
        - The rogue PID is confirmed terminated.
        - The port is released and immediately bindable.
        """
        test_port = 10850
        self.ports_to_clean.append(test_port)

        sync_ready_file = os.path.join(PROJECT_ROOT, "tests", "_adv_close_wait_ready.tmp")
        self.temp_files_to_clean.append(sync_ready_file)

        # Alien server script: binds, listens, accepts a client, client closes, server sleeps holding CLOSE_WAIT
        alien_server_code = f"""
import socket, sys, time, os

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('127.0.0.1', {test_port}))
s.listen(1)

with open(r"{sync_ready_file}", "w") as f:
    f.write(str(os.getpid()))

conn, addr = s.accept()
# Close listening socket so only conn remains on local port
s.close()

# Wait for client to close connection, triggering CLOSE_WAIT
buf = conn.recv(1024) # Client will send empty on close

# Server intentionally DOES NOT close conn, keeping socket in CLOSE_WAIT
time.sleep(60)
"""
        alien_cmd = [sys.executable, "-c", alien_server_code]
        alien_pid = process_daemon.spawn_detached_process(alien_cmd)
        self.pids_to_clean.append(alien_pid)

        # Wait for alien server to write ready file
        for _ in range(30):
            if os.path.exists(sync_ready_file):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(sync_ready_file), "Alien server failed to start")

        # Client connects then immediately shuts down write end to trigger CLOSE_WAIT on server
        client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_sock.connect(("127.0.0.1", test_port))
        time.sleep(0.1)
        client_sock.shutdown(socket.SHUT_WR)
        client_sock.close()
        time.sleep(0.3)

        # Verify alien process is alive
        self.assertTrue(process_daemon.is_pid_alive(alien_pid), "Alien process died prematurely")

        # Evict alien process holding CLOSE_WAIT socket
        evicted = process_daemon.terminate_processes_by_port(test_port, timeout=4.0)
        self.assertTrue(evicted, f"terminate_processes_by_port failed to evict alien PID {alien_pid} in CLOSE_WAIT")

        # Verify alien process is dead
        self.assertFalse(process_daemon.is_pid_alive(alien_pid), f"Alien PID {alien_pid} still alive after eviction")

        # Verify port can now be bound cleanly
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            test_sock.bind(("127.0.0.1", test_port))
            test_sock.listen(1)
            bound_ok = True
        except OSError as e:
            bound_ok = False
            self.fail(f"Port {test_port} could not be rebound after CLOSE_WAIT eviction: {e}")
        finally:
            test_sock.close()

        self.assertTrue(bound_ok, "Port 10850 should be re-bindable after eviction")

    def test_03_alien_process_eviction_none_state(self):
        """
        [Adversarial 2.2] Alien Process Eviction: Port holding in NONE state (bound but non-listening).

        Windows behavior:
        When a process binds a socket to a local port but does not call listen(),
        psutil reports status as 'NONE' and netstat lists the port without 'LISTENING'.
        The old terminate_processes_by_port filtered for CONN_LISTEN and missed these.

        Empirically verifies:
        - An alien process binds port 10850 without listening (state NONE).
        - terminate_processes_by_port(10850) terminates the alien process.
        - Port 10850 is freed.
        """
        test_port = 10850
        self.ports_to_clean.append(test_port)

        sync_none_file = os.path.join(PROJECT_ROOT, "tests", "_adv_none_ready.tmp")
        self.temp_files_to_clean.append(sync_none_file)

        alien_none_code = f"""
import socket, sys, time, os

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.bind(('127.0.0.1', {test_port}))
# Intentionally DO NOT call listen() -> socket is bound in state NONE

with open(r"{sync_none_file}", "w") as f:
    f.write(str(os.getpid()))

time.sleep(60)
"""
        alien_cmd = [sys.executable, "-c", alien_none_code]
        alien_pid = process_daemon.spawn_detached_process(alien_cmd)
        self.pids_to_clean.append(alien_pid)

        # Wait for sync file
        for _ in range(30):
            if os.path.exists(sync_none_file):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(sync_none_file), "Alien NONE server failed to start")
        time.sleep(0.2)

        self.assertTrue(process_daemon.is_pid_alive(alien_pid), "Alien NONE process died prematurely")

        # Evict alien process
        evicted = process_daemon.terminate_processes_by_port(test_port, timeout=4.0)
        self.assertTrue(evicted, f"terminate_processes_by_port failed to evict alien PID {alien_pid} in state NONE")

        # Verify alien process is terminated
        self.assertFalse(process_daemon.is_pid_alive(alien_pid), f"Alien PID {alien_pid} still alive after eviction")

        # Verify port can be bound
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            test_sock.bind(("127.0.0.1", test_port))
            test_sock.listen(1)
            bound_ok = True
        except OSError as e:
            bound_ok = False
            self.fail(f"Port {test_port} could not be bound after NONE eviction: {e}")
        finally:
            test_sock.close()

        self.assertTrue(bound_ok)

    # =========================================================================
    # 3. RAPID SEQUENTIAL CYCLES: XRAY CORE
    # =========================================================================

    def test_04_rapid_sequential_xray_cycles(self):
        """
        [Adversarial 3.1] Rapid Sequential Cycles: 10 back-to-back start/stop cycles of Xray core.

        Empirically verifies:
        - 10 consecutive cycles of start_proxy() and stop_proxy() with real xray.exe.
        - Extended 3.5s port unbind timeout prevents false-negative timeouts under load.
        - Zero port collision errors (WSAEADDRINUSE).
        - PID_FILE is cleanly created and cleaned up on each cycle.
        """
        xray_path = proxy_core.get_xray_path()
        if not xray_path or not os.path.exists(xray_path):
            self.skipTest(f"xray.exe not found at {xray_path}")

        test_port = get_free_port(19400)
        self.ports_to_clean.append(test_port)
        self.ports_to_clean.append(test_port + 1)

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test_rapid"

        cycle_times = []
        for cycle in range(1, 11):
            t_start_time = time.time()
            success, msg = proxy_core.start_proxy(
                link_url=dummy_link,
                proxy_port=test_port,
                core_path=xray_path,
                enable_system_proxy=False
            )
            self.assertTrue(success, f"Cycle {cycle}: start_proxy failed: {msg}")
            self.assertTrue(process_daemon.is_port_in_use(test_port), f"Cycle {cycle}: Port {test_port} not listening")

            stopped = proxy_core.stop_proxy(proxy_port=test_port)
            self.assertTrue(stopped, f"Cycle {cycle}: stop_proxy returned False")
            self.assertFalse(process_daemon.is_port_in_use(test_port), f"Cycle {cycle}: Port {test_port} still in use")
            self.assertFalse(process_daemon.is_port_in_use(test_port + 1), f"Cycle {cycle}: SOCKS port still in use")

            cycle_times.append(time.time() - t_start_time)

        self.assertEqual(len(cycle_times), 10)
        # Verify no lingering PID file
        self.assertFalse(os.path.exists(proxy_core.PID_FILE), "PID_FILE lingered after 10 rapid cycles")

    def test_05_immediate_re_start_without_sleep(self):
        """
        [Adversarial 3.2] Immediate Re-start Without Sleep.
        Calls start_proxy() twice consecutively without calling stop_proxy() in between.
        Verifies internal stop_proxy() cleans up previous core and starts new core seamlessly.
        """
        xray_path = proxy_core.get_xray_path()
        if not xray_path or not os.path.exists(xray_path):
            self.skipTest("xray.exe not found")

        test_port = get_free_port(19500)
        self.ports_to_clean.append(test_port)
        self.ports_to_clean.append(test_port + 1)

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test_immediate"

        # First start
        s1, m1 = proxy_core.start_proxy(dummy_link, proxy_port=test_port, core_path=xray_path, enable_system_proxy=False)
        self.assertTrue(s1, f"First start failed: {m1}")
        self.assertTrue(process_daemon.is_port_in_use(test_port))

        # Immediate second start (overwriting first)
        s2, m2 = proxy_core.start_proxy(dummy_link, proxy_port=test_port, core_path=xray_path, enable_system_proxy=False)
        self.assertTrue(s2, f"Second immediate start failed: {m2}")
        self.assertTrue(process_daemon.is_port_in_use(test_port))

        # Clean stop
        stopped = proxy_core.stop_proxy(proxy_port=test_port)
        self.assertTrue(stopped)
        self.assertFalse(process_daemon.is_port_in_use(test_port))

    # =========================================================================
    # 4. MODULAR PURITY & TKINTER PURGE VERIFICATION
    # =========================================================================

    def test_06_modular_imports_and_tkinter_purge(self):
        """
        [Adversarial 4.1] Modular Architecture & Tkinter Purge.
        Verifies:
        - All 14 modules import cleanly.
        - 'tkinter' is NOT imported into sys.modules.
        - launcher.py bootstrap script is < 50 lines.
        """
        # Run in separate clean Python subprocess to guarantee pristine sys.modules
        check_script = """
import sys
import launcher
import core_manager
from modules import (
    constants,
    config_parser,
    config_store,
    net_routing,
    proxy_config_gen,
    process_daemon,
    proxy_daemon,
    proxy_core,
    system_proxy,
    network_tester,
    app_detector,
    app_launcher,
    ui_bridge,
    ui_lifecycle,
)

assert 'tkinter' not in sys.modules, f"Tkinter detected in sys.modules: {sys.modules.get('tkinter')}"
print("PURITY_VERIFIED")
"""
        proc = subprocess.run(
            [sys.executable, "-c", check_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Modular check failed: {proc.stderr}")
        self.assertIn("PURITY_VERIFIED", proc.stdout)

        # Check launcher.py line count
        launcher_path = os.path.join(PROJECT_ROOT, "launcher.py")
        with open(launcher_path, "r", encoding="utf-8") as lf:
            lines = [l for l in lf.readlines() if l.strip()]
        self.assertLessEqual(len(lines), 50, f"launcher.py has {len(lines)} non-empty lines; must be <= 50")

    def test_07_core_manager_facade_backward_compatibility(self):
        """
        [Adversarial 4.2] core_manager Facade Backward Compatibility.
        Verifies core_manager re-exports all public symbols expected by older callers.
        """
        import core_manager

        expected_symbols = [
            "start_proxy",
            "stop_proxy",
            "is_proxy_running",
            "get_xray_path",
            "get_singbox_path",
            "launch_antigravity",
            "set_system_proxy",
            "disable_system_proxy",
            "is_vpn_active",
            "get_physical_ip",
            "spawn_detached_process",
            "is_pid_alive",
            "terminate_pid",
            "terminate_processes_by_port",
            "GatewayBridge",
        ]
        for sym in expected_symbols:
            self.assertTrue(
                hasattr(core_manager, sym),
                f"core_manager facade is missing backward compatibility symbol '{sym}'"
            )


if __name__ == "__main__":
    unittest.main()
