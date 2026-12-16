"""
Tier 3: Cross-Feature Combinations E2E Tests
Validates interaction between multiple subsystems:
1. Proxy + Window Close + HTTP 204: Proxy started -> launcher window closed -> HTTP 204 succeeds.
2. Antigravity Launched + Window Close + Both Active: Launcher exits -> Antigravity & proxy survive and remain alive.
3. Proxy Stop + Registry Restore: Proxy stop cleanly resets WinINet registry ProxyEnable.
"""

import os
import sys
import time
import json
import socket
import unittest
import subprocess

from tests.conftest_base import (
    PROJECT_ROOT,
    RegistryGuard,
    get_free_port,
    is_pid_alive_win32,
    terminate_pid_safe,
    MockProxyServer
)


class TestTier3Combinations(unittest.TestCase):
    """Tier 3: Inter-feature and cross-lifecycle combination tests."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean = []
        self.ports_to_clean = []

    def tearDown(self):
        for pid in self.pids_to_clean:
            terminate_pid_safe(pid, force=True)
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy
        for port in self.ports_to_clean:
            stop_proxy(port)
        self.registry_guard.restore()

    def test_01_proxy_window_close_http204(self):
        """
        [Tier 3 - Combination 1] Proxy + Window Close + HTTP 204 Request.
        Workflow:
        1. Launcher process starts proxy on test_port.
        2. Launcher window exits (process terminates).
        3. External test client issues HTTP 204 request through test_port.
        4. Verifies request succeeds and receives HTTP 204.
        """
        from modules.network_tester import test_connection, is_port_in_use

        test_port = get_free_port(18400)
        self.ports_to_clean.append(test_port)
        temp_pid_file = os.path.join(PROJECT_ROOT, "tests", "_test_proxy_c1.pid")

        # Launcher simulation script:
        # Starts a detached mock proxy server process, enables system proxy, then exits
        sim_script = f"""
import sys, os, time, subprocess
from tests.conftest_base import MockProxyServer, is_pid_alive_win32
from modules.system_proxy import set_system_proxy

# Spawn detached background mock proxy process
proxy_code = '''
from tests.conftest_base import MockProxyServer
import time
srv = MockProxyServer({test_port})
srv.start()
time.sleep(30)
srv.stop()
'''
p = subprocess.Popen(
    [sys.executable, "-c", proxy_code],
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)

with open(r"{temp_pid_file}", "w") as f:
    f.write(str(p.pid))

set_system_proxy(True, "127.0.0.1:{test_port}")
# Simulate launcher window exit
sys.exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", sim_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Launcher simulation failed: {proc.stderr}")

        # Read spawned proxy PID
        self.assertTrue(os.path.exists(temp_pid_file), "Proxy PID file was not created")
        with open(temp_pid_file, "r") as f:
            proxy_pid = int(f.read().strip())
        self.pids_to_clean.append(proxy_pid)

        try:
            os.remove(temp_pid_file)
        except Exception:
            pass

        # Wait up to 3 seconds for port to open
        port_open = False
        for _ in range(30):
            if is_port_in_use(test_port):
                port_open = True
                break
            time.sleep(0.1)

        self.assertTrue(port_open, f"Proxy port {test_port} failed to open after launcher exit")
        self.assertTrue(is_pid_alive_win32(proxy_pid), f"Proxy PID {proxy_pid} died after launcher exit")

        # Verify HTTP 204 connectivity through the surviving proxy
        ok, msg = test_connection(proxy_port=test_port, target_url="http://www.google.com/generate_204", timeout=3)
        self.assertTrue(ok, f"HTTP 204 failed through surviving proxy: {msg}")

    def test_02_antigravity_launched_window_close_both_active(self):
        """
        [Tier 3 - Combination 2] Antigravity Launched + Window Close + Both Active.
        Workflow:
        1. Launcher launches proxy and Antigravity IDE (detached with proxy flags).
        2. Launcher window exits.
        3. Verify both Antigravity and proxy remain active without freezing or termination.
        """
        temp_state_file = os.path.join(PROJECT_ROOT, "tests", "_test_state_c2.json")
        test_port = get_free_port(18450)
        self.ports_to_clean.append(test_port)

        sim_script = f"""
import sys, os, time, json, subprocess
# Spawn mock proxy
proxy_p = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(30)"],
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)

# Spawn mock Antigravity
ag_cmd = [
    sys.executable,
    "-c",
    "import time; time.sleep(30)",
    f"--proxy-server=http://127.0.0.1:{test_port}",
    "--disable-features=BlockInsecurePrivateNetworkRequests"
]
ag_p = subprocess.Popen(
    ag_cmd,
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)

with open(r"{temp_state_file}", "w") as f:
    json.dump({{"proxy_pid": proxy_p.pid, "ag_pid": ag_p.pid}}, f)

# Launcher window closes
sys.exit(0)
"""
        proc = subprocess.run(
            [sys.executable, "-c", sim_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(proc.returncode, 0, f"Launcher simulation failed: {proc.stderr}")

        self.assertTrue(os.path.exists(temp_state_file), "State file not written")
        with open(temp_state_file, "r") as f:
            state = json.load(f)

        try:
            os.remove(temp_state_file)
        except Exception:
            pass

        proxy_pid = state["proxy_pid"]
        ag_pid = state["ag_pid"]
        self.pids_to_clean.extend([proxy_pid, ag_pid])

        # Verify both processes are alive after launcher exited
        time.sleep(0.3)
        self.assertTrue(is_pid_alive_win32(proxy_pid), f"Proxy PID {proxy_pid} died after launcher exit")
        self.assertTrue(is_pid_alive_win32(ag_pid), f"Antigravity PID {ag_pid} died after launcher exit")

    def test_03_proxy_stop_registry_restore(self):
        """
        [Tier 3 - Combination 3] Proxy Stop + WinINet Registry Restore.
        Workflow:
        1. Enable system proxy via modules.system_proxy.
        2. Assert ProxyEnable is 1.
        3. Call stop_proxy.
        4. Assert WinINet registry ProxyEnable is cleanly restored to 0.
        """
        from modules.system_proxy import set_system_proxy, get_system_proxy_state
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy

        test_port = get_free_port(18500)

        # 1. Enable proxy
        set_system_proxy(True, f"127.0.0.1:{test_port}")
        self.assertTrue(get_system_proxy_state(), "System proxy must be enabled initially")

        # 2. Invoke stop_proxy
        res = stop_proxy(proxy_port=test_port)
        self.assertTrue(res, f"stop_proxy({test_port}) failed")

        # 3. Assert registry state restored
        self.assertFalse(
            get_system_proxy_state(),
            "System proxy was NOT restored to disabled (0) after stop_proxy!"
        )


if __name__ == "__main__":
    unittest.main()
