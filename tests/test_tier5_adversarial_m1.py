"""
Tier 5: Adversarial Stress Test Suite for Milestone 1
Empirically stress-tests process lifecycle, handle inheritance, stream isolation,
and rapid concurrent start/stop cycles against hostile and edge conditions.
"""

import os
import sys
import time
import socket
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

try:
    import modules.process_daemon as process_daemon
except ImportError:
    process_daemon = None

try:
    import modules.proxy_daemon as proxy_daemon
except ImportError:
    proxy_daemon = None

try:
    import modules.proxy_core as proxy_core
except ImportError:
    proxy_core = None

try:
    import modules.app_launcher as app_launcher
except ImportError:
    app_launcher = None

try:
    import modules.system_proxy as system_proxy
except ImportError:
    system_proxy = None


class TestTier5AdversarialM1(unittest.TestCase):
    """Empirical adversarial stress test harness for Milestone 1."""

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

        # 2. Terminate all tracked PIDs
        for pid in self.pids_to_clean:
            if process_daemon and hasattr(process_daemon, "terminate_pid"):
                process_daemon.terminate_pid(pid, force=True)
            else:
                terminate_pid_safe(pid, force=True)

        # 3. Clean up any lingering ports
        for port in self.ports_to_clean:
            if process_daemon and hasattr(process_daemon, "terminate_processes_by_port"):
                process_daemon.terminate_processes_by_port(port)

        # 4. Restore registry
        self.registry_guard.restore()

    # =========================================================================
    # DIMENSION 1: HANDLE INHERITANCE & DESCRIPTOR HYGIENE
    # =========================================================================

    def test_adv_01_parent_socket_handle_not_inherited(self):
        """
        [Adversarial 1.1] Parent Socket Handle Inheritance Prevention.
        Verify child processes spawned via spawn_detached_process DO NOT inherit
        listening socket handles from the parent process.
        
        Failure Mode:
        If child inherits parent socket handle, closing the socket in the parent
        leaves the port held open by the child in the OS kernel, preventing re-binding
        (WSAEADDRINUSE / WinError 10048).
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")
        test_port = get_free_port(18500)
        self.ports_to_clean.append(test_port)

        # 1. Parent process binds and listens on test_port
        parent_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        parent_sock.bind(("127.0.0.1", test_port))
        parent_sock.listen(5)

        # 2. Parent spawns a detached child process that will live for 10 seconds
        child_cmd = [sys.executable, "-c", "import time; time.sleep(10)"]
        child_pid = process_daemon.spawn_detached_process(child_cmd)
        self.assertGreater(child_pid, 0)
        self.pids_to_clean.append(child_pid)

        # 3. Parent closes its listening socket
        parent_sock.close()
        time.sleep(0.1)

        # 4. Parent attempts to immediately re-bind to the exact same port
        rebound_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            # If the child inherited the handle, this will raise OSError 10048
            rebound_sock.bind(("127.0.0.1", test_port))
            rebound_sock.listen(1)
            rebound_ok = True
        except OSError as e:
            rebound_ok = False
            self.fail(f"Child process {child_pid} inherited parent socket handle! Failed to re-bind port {test_port}: {e}")
        finally:
            rebound_sock.close()

        self.assertTrue(rebound_ok, "Socket should be re-bindable immediately after parent closes it")

    def test_adv_02_parent_file_handle_not_inherited(self):
        """
        [Adversarial 1.2] Parent File Handle Lock Inheritance Prevention.
        Verify child processes DO NOT inherit open file handles / locks from parent.
        
        Failure Mode:
        On Windows, if child inherits open file descriptors, the file remains locked
        in the OS file table even after the parent closes its descriptor, causing
        PermissionError when attempting to delete, overwrite, or exclusively access it.
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")
        temp_locked_file = os.path.join(PROJECT_ROOT, "tests", "_adv_test_file_lock.tmp")
        self.temp_files_to_clean.append(temp_locked_file)

        # 1. Parent opens a file
        parent_fd = open(temp_locked_file, "w", encoding="utf-8")
        parent_fd.write("Parent initial locked content\n")
        parent_fd.flush()

        # 2. Parent spawns detached child
        child_cmd = [sys.executable, "-c", "import time; time.sleep(10)"]
        child_pid = process_daemon.spawn_detached_process(child_cmd)
        self.pids_to_clean.append(child_pid)

        # 3. Parent closes its file descriptor
        parent_fd.close()
        time.sleep(0.1)

        # 4. Parent attempts to remove the file immediately while child is still alive
        try:
            os.remove(temp_locked_file)
            deleted_ok = True
        except PermissionError as pe:
            deleted_ok = False
            self.fail(f"Child process {child_pid} inherited open file handle! os.remove failed with PermissionError: {pe}")

        self.assertTrue(deleted_ok, "Parent file handle should not be leaked to detached child")

    def test_adv_03_log_descriptor_hygiene(self):
        """
        [Adversarial 1.3] Log Descriptor Cleanup in spawn_detached_process.
        Verify that passing log_file to spawn_detached_process:
        - Closes the parent's descriptor immediately in finally:
        - Allows child to continue writing to the log
        - Allows parent to read, append, and access the log without file locking errors
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")
        log_file = os.path.join(PROJECT_ROOT, "tests", "_adv_log_test.log")
        self.temp_files_to_clean.append(log_file)

        child_script = """
import sys, time
for i in range(10):
    sys.stdout.write(f"LINE_{i}\\n")
    sys.stdout.flush()
    time.sleep(0.05)
"""
        child_cmd = [sys.executable, "-c", child_script]
        child_pid = process_daemon.spawn_detached_process(child_cmd, log_file=log_file)
        self.pids_to_clean.append(child_pid)

        # Parent should immediately be able to open log_file for reading or appending
        # without encountering WinError 32 (file lock sharing violation)
        try:
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                _ = f.read()
            parent_read_ok = True
        except PermissionError as e:
            parent_read_ok = False
            self.fail(f"Parent descriptor was not properly decoupled: {e}")

        self.assertTrue(parent_read_ok)

        # Wait for child to complete
        for _ in range(30):
            if not process_daemon.is_pid_alive(child_pid):
                break
            time.sleep(0.1)

        with open(log_file, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("LINE_0", content)
        self.assertIn("LINE_9", content)

    # =========================================================================
    # DIMENSION 2: STREAM ISOLATION & PIPE BUFFER SATURATION
    # =========================================================================

    def test_adv_04_devnull_stream_saturation_no_deadlock(self):
        """
        [Adversarial 2.1] DEVNULL Stream Saturation / High Volume Output.
        Verify that a detached process writing massive amounts of data (10 MB+)
        to stdout and stderr with log_file=None DOES NOT block or deadlock.
        
        Failure Mode:
        If subprocess.PIPE is mistakenly used instead of DEVNULL, the 64KB OS pipe
        buffer fills up and the child process hangs indefinitely in WriteFile.
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")

        # Python script that generates 10MB of stdout and 5MB of stderr
        heavy_writer_script = """
import sys
chunk = "X" * 1024 * 64 # 64KB chunk
for _ in range(160): # 160 * 64KB = 10 MB stdout
    sys.stdout.write(chunk)
    sys.stdout.flush()
for _ in range(80):  # 80 * 64KB = 5 MB stderr
    sys.stderr.write(chunk)
    sys.stderr.flush()
sys.exit(0)
"""
        cmd = [sys.executable, "-c", heavy_writer_script]
        t0 = time.time()
        child_pid = process_daemon.spawn_detached_process(cmd, log_file=None)
        self.pids_to_clean.append(child_pid)

        # With DEVNULL, writing 15MB should complete within 3 seconds
        finished = False
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if not process_daemon.is_pid_alive(child_pid):
                finished = True
                break
            time.sleep(0.1)

        elapsed = time.time() - t0
        self.assertTrue(
            finished,
            f"Child process {child_pid} deadlocked on stream write! Possible pipe buffer saturation (elapsed {elapsed:.2f}s)"
        )

    def test_adv_05_heavy_log_file_throughput(self):
        """
        [Adversarial 2.2] High Throughput Log File Redirection.
        Verify that stdout/stderr redirected to an actual log file writes 5MB
        without hanging, buffer overflow, or file corruption.
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")
        log_file = os.path.join(PROJECT_ROOT, "tests", "_adv_heavy_log.log")
        self.temp_files_to_clean.append(log_file)

        script = """
import sys
line = "LOG_RECORD_PAYLOAD_TEST_STRING_0123456789ABCDEF\\n" # 48 bytes
for _ in range(100000): # ~4.8 MB
    sys.stdout.write(line)
sys.stdout.flush()
sys.exit(0)
"""
        cmd = [sys.executable, "-c", script]
        t0 = time.time()
        child_pid = process_daemon.spawn_detached_process(cmd, log_file=log_file)
        self.pids_to_clean.append(child_pid)

        finished = False
        deadline = time.time() + 6.0
        while time.time() < deadline:
            if not process_daemon.is_pid_alive(child_pid):
                finished = True
                break
            time.sleep(0.1)

        self.assertTrue(finished, f"Child deadlocked writing to log file after {time.time() - t0:.2f}s")
        self.assertTrue(os.path.exists(log_file))
        file_size = os.path.getsize(log_file)
        self.assertGreaterEqual(file_size, 4_500_000, f"Expected ~4.8MB log file, got {file_size} bytes")

    # =========================================================================
    # DIMENSION 3: CONCURRENCY & RAPID START/STOP/RESTART CYCLES
    # =========================================================================

    def test_adv_06_rapid_sequential_start_stop_cycles(self):
        """
        [Adversarial 3.1] Rapid Sequential Start/Stop Daemon Cycles.
        Executes 5 rapid back-to-back start_proxy and stop_proxy cycles with
        real core executable to verify:
        - No port collisions or WSAEADDRINUSE errors on immediate restart.
        - No orphaned core processes left lingering in OS.
        - PID_FILE is cleanly updated and removed.
        """
        daemon_mod = proxy_daemon or proxy_core
        self.assertIsNotNone(daemon_mod, "proxy_daemon or proxy_core must be available")

        # Resolve xray executable
        xray_path = daemon_mod.get_xray_path()
        if not xray_path or not os.path.exists(xray_path):
            self.skipTest(f"xray.exe not found at {xray_path}; skipping real-core cycle test")

        test_port = get_free_port(18600)
        self.ports_to_clean.append(test_port)
        self.ports_to_clean.append(test_port + 1)

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test_adv"

        for cycle in range(1, 6):
            # 1. Start core
            success, msg = daemon_mod.start_proxy(
                link_url=dummy_link,
                proxy_port=test_port,
                core_path=xray_path,
                enable_system_proxy=False
            )
            self.assertTrue(success, f"Cycle {cycle}: start_proxy failed: {msg}")
            self.assertTrue(process_daemon.is_port_in_use(test_port), f"Cycle {cycle}: Port {test_port} not listening")

            # 2. Immediate Stop core
            stopped = daemon_mod.stop_proxy(proxy_port=test_port)
            self.assertTrue(stopped, f"Cycle {cycle}: stop_proxy returned False")
            self.assertFalse(process_daemon.is_port_in_use(test_port), f"Cycle {cycle}: Port {test_port} still in use")
            self.assertFalse(process_daemon.is_port_in_use(test_port + 1), f"Cycle {cycle}: SOCKS port still in use")

    def test_adv_07_concurrent_start_stop_safety(self):
        """
        [Adversarial 3.2] Concurrent Start/Stop Thread Race Safety.
        Simulates race conditions where multiple threads invoke start_proxy
        and stop_proxy concurrently.
        Verifies no unhandled exceptions or deadlocks occur and the final state
        is cleanly recoverable.
        """
        daemon_mod = proxy_daemon or proxy_core
        self.assertIsNotNone(daemon_mod, "proxy_daemon or proxy_core must be available")
        xray_path = daemon_mod.get_xray_path()
        if not xray_path or not os.path.exists(xray_path):
            self.skipTest("xray.exe not found")

        test_port = get_free_port(18700)
        self.ports_to_clean.append(test_port)
        self.ports_to_clean.append(test_port + 1)

        dummy_link = "vless://11111111-1111-1111-1111-111111111111@127.0.0.1:443?type=tcp&encryption=none#test_adv_race"
        errors = []

        def worker_start():
            try:
                daemon_mod.start_proxy(dummy_link, proxy_port=test_port, core_path=xray_path, enable_system_proxy=False)
            except Exception as e:
                errors.append(f"start_proxy exception: {e}")

        def worker_stop():
            try:
                daemon_mod.stop_proxy(proxy_port=test_port)
            except Exception as e:
                errors.append(f"stop_proxy exception: {e}")

        threads = []
        for _ in range(3):
            t1 = threading.Thread(target=worker_start)
            t2 = threading.Thread(target=worker_stop)
            threads.extend([t1, t2])

        for t in threads:
            t.start()
        for t in threads:
            t.join()  # Wait for all worker threads to complete fully before testing final stop

        # Ensure no unexpected crashes/unhandled exceptions occurred
        self.assertEqual(errors, [], f"Encountered unexpected exceptions during concurrent operations: {errors}")

        # Final cleanup: stop_proxy must be able to restore clean state
        daemon_mod.stop_proxy(proxy_port=test_port)
        time.sleep(0.5)
        self.assertFalse(process_daemon.is_port_in_use(test_port), "Port should be clean after final stop_proxy")

    def test_adv_08_port_hijacking_alien_process_eviction(self):
        """
        [Adversarial 3.3] Port Hijacking & Alien Process Eviction.
        Spawns a rogue dummy process listening on test_port.
        Verifies terminate_processes_by_port forcibly terminates the rogue PID
        and frees the port for proxy binding.
        """
        self.assertIsNotNone(process_daemon, "modules.process_daemon must be present")
        test_port = get_free_port(18800)
        self.ports_to_clean.append(test_port)

        rogue_script = os.path.join(PROJECT_ROOT, "tests", "_adv_rogue_server.py")
        self.temp_files_to_clean.append(rogue_script)
        with open(rogue_script, "w", encoding="utf-8") as rf:
            rf.write(f"""import socket, time
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('127.0.0.1', {test_port}))
s.listen(5)
time.sleep(30)
""")

        # Spawn rogue process
        rogue_cmd = [sys.executable, rogue_script]
        rogue_pid = process_daemon.spawn_detached_process(rogue_cmd)
        self.pids_to_clean.append(rogue_pid)

        # Wait until rogue port is listening
        for _ in range(30):
            if process_daemon.is_port_in_use(test_port):
                break
            time.sleep(0.1)
        self.assertTrue(process_daemon.is_port_in_use(test_port), "Rogue process did not bind port")

        # Evict rogue process using terminate_processes_by_port
        evicted = process_daemon.terminate_processes_by_port(test_port)
        self.assertTrue(evicted, f"terminate_processes_by_port({test_port}) failed to evict rogue PID {rogue_pid}")
        self.assertFalse(process_daemon.is_port_in_use(test_port), "Port should be free after eviction")
        self.assertFalse(process_daemon.is_pid_alive(rogue_pid), "Rogue process should be terminated")

    def test_adv_09_antigravity_flags_and_env_isolation(self):
        """
        [Adversarial 3.4] Antigravity Launch Configuration & Flag Correctness.
        Verify launch_antigravity configures proxy flags, sanitizes ELECTRON_RUN_AS_NODE,
        and sets proxy environment variables.
        """
        self.assertIsNotNone(app_launcher, "modules.app_launcher must be present")
        test_port = get_free_port(18900)

        # Create a mock Antigravity executable that dumps its sys.argv and os.environ to JSON
        mock_app_script = os.path.join(PROJECT_ROOT, "tests", "_mock_antigravity_dump.py")
        dump_output_file = os.path.join(PROJECT_ROOT, "tests", "_mock_antigravity_dump.json")
        self.temp_files_to_clean.extend([mock_app_script, dump_output_file])

        with open(mock_app_script, "w", encoding="utf-8") as f:
            f.write(f"""
import sys, os, json
data = {{
    "argv": sys.argv,
    "env": dict(os.environ)
}}
with open(r"{dump_output_file}", "w", encoding="utf-8") as out:
    json.dump(data, out)
sys.exit(0)
""")

        # We can pass python executable with script as fake antigravity path wrapper
        import unittest.mock as mock
        with mock.patch("os.path.exists", return_value=True):
            # Patch spawn_detached_process to capture cmd and env
            captured = {}
            def fake_spawn(cmd, cwd=None, env=None, log_file=None):
                captured["cmd"] = cmd
                captured["env"] = env
                return 12345

            with mock.patch("modules.app_launcher.spawn_detached_process", side_effect=fake_spawn):
                # Set dummy ELECTRON_RUN_AS_NODE in os.environ to verify it gets stripped
                os.environ["ELECTRON_RUN_AS_NODE"] = "1"
                try:
                    success, msg = app_launcher.launch_antigravity(
                        r"C:\Program Files\Antigravity\Antigravity.exe",
                        with_proxy=True,
                        proxy_port=test_port,
                        enable_system_proxy=False
                    )
                finally:
                    os.environ.pop("ELECTRON_RUN_AS_NODE", None)

                self.assertTrue(success, f"launch_antigravity failed: {msg}")
                cmd = captured.get("cmd", [])
                env = captured.get("env", {})

                # Verify Chromium flags
                cmd_str = " ".join(cmd)
                self.assertIn(f"--proxy-server=http://127.0.0.1:{test_port}", cmd_str)
                self.assertIn("--proxy-bypass-list=", cmd_str)
                self.assertIn("--disable-features=BlockInsecurePrivateNetworkRequests", cmd_str)

                # Verify ELECTRON_RUN_AS_NODE was stripped
                self.assertNotIn("ELECTRON_RUN_AS_NODE", env)

                # Verify Environment Variables
                self.assertEqual(env.get("HTTP_PROXY"), f"http://127.0.0.1:{test_port}")
                self.assertEqual(env.get("HTTPS_PROXY"), f"http://127.0.0.1:{test_port}")
                self.assertEqual(env.get("ALL_PROXY"), f"socks5://127.0.0.1:{test_port + 1}")
                self.assertEqual(env.get("http_proxy"), f"http://127.0.0.1:{test_port}")
                self.assertEqual(env.get("https_proxy"), f"http://127.0.0.1:{test_port}")


if __name__ == "__main__":
    unittest.main()
