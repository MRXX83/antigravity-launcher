"""
Tier 4: Real-World Scenarios E2E Tests
Validates the complete end-to-end user launch workflow:
1. Start proxy daemon / core.
2. Launch Antigravity IDE with proxy arguments and environment variables.
3. Close launcher window.
4. Verify Antigravity and proxy core processes continue running detached.
5. Verify Windows system proxy remains active.
6. Verify live network connectivity (HTTP 204) through the proxy port.
7. Clean stop of core and restoration of system settings.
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


class TestTier4RealWorld(unittest.TestCase):
    """Tier 4: Complete end-to-end user journey simulation."""

    def setUp(self):
        self.registry_guard = RegistryGuard()
        self.registry_guard.save()
        self.pids_to_clean = []
        self.ports_to_clean = []

    def tearDown(self):
        # Terminate any remaining test processes
        for pid in self.pids_to_clean:
            terminate_pid_safe(pid, force=True)
        # Stop proxy cores
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy
        for port in self.ports_to_clean:
            stop_proxy(port)
        # Restore registry
        self.registry_guard.restore()

    def test_full_end_to_end_launch_workflow(self):
        """
        [Tier 4 - Real World] Full Launch Workflow:
        Start Proxy -> Launch Antigravity -> Close Window -> Verify Both Alive ->
        Verify Proxy Active -> Verify HTTP 204 Connectivity -> Clean Stop.
        """
        from modules.network_tester import test_connection, is_port_in_use
        from modules.system_proxy import get_system_proxy_state
        try:
            from modules.proxy_daemon import stop_proxy
        except ImportError:
            from modules.proxy_core import stop_proxy

        test_port = get_free_port(18600)
        self.ports_to_clean.append(test_port)
        temp_flow_file = os.path.join(PROJECT_ROOT, "tests", "_test_e2e_flow.json")

        # Launcher simulation subprocess performing the full user launch sequence
        e2e_flow_script = f"""
import sys, os, time, json, subprocess
from tests.conftest_base import MockProxyServer
from modules.system_proxy import set_system_proxy

# Step 1: Start proxy server (using detached MockProxyServer process)
proxy_code = '''
from tests.conftest_base import MockProxyServer
import time
srv = MockProxyServer({test_port})
srv.start()
time.sleep(45)
srv.stop()
'''
proxy_proc = subprocess.Popen(
    [sys.executable, "-c", proxy_code],
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)

# Step 2: Configure system proxy for Antigravity
set_system_proxy(True, "127.0.0.1:{test_port}")

# Step 3: Launch Antigravity IDE (detached mock executable with Chrome proxy flags)
antigravity_cmd = [
    sys.executable,
    "-c",
    "import time; time.sleep(45)",
    f"--proxy-server=http://127.0.0.1:{test_port}",
    "--proxy-bypass-list=127.0.0.1;localhost;<local>;*.local;antigravity-unleash.goog",
    "--disable-features=BlockInsecurePrivateNetworkRequests"
]
ag_proc = subprocess.Popen(
    antigravity_cmd,
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)

# Record PIDs for verification
with open(r"{temp_flow_file}", "w") as f:
    json.dump({{"proxy_pid": proxy_proc.pid, "ag_pid": ag_proc.pid}}, f)

# Step 4: User closes the launcher window (parent process exits)
sys.exit(0)
"""
        run_res = subprocess.run(
            [sys.executable, "-c", e2e_flow_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(run_res.returncode, 0, f"Launcher flow script failed: {run_res.stderr}")

        # Verify state file was written
        self.assertTrue(os.path.exists(temp_flow_file), "E2E flow state file was not created")
        with open(temp_flow_file, "r") as f:
            state = json.load(f)

        try:
            os.remove(temp_flow_file)
        except Exception:
            pass

        proxy_pid = state["proxy_pid"]
        ag_pid = state["ag_pid"]
        self.pids_to_clean.extend([proxy_pid, ag_pid])

        # Step 5 & 6: Verify Antigravity and proxy core processes continue running detached
        time.sleep(0.5)
        self.assertTrue(
            is_pid_alive_win32(ag_pid),
            f"Antigravity IDE process (PID {ag_pid}) terminated when launcher window closed!"
        )
        self.assertTrue(
            is_pid_alive_win32(proxy_pid),
            f"Proxy core daemon (PID {proxy_pid}) terminated when launcher window closed!"
        )

        # Step 7: Verify Windows system proxy remains active
        self.assertTrue(
            get_system_proxy_state(),
            "Windows system proxy was prematurely disabled when launcher window closed!"
        )

        # Step 8: Verify Google HTTP 204 connectivity through the active proxy port
        port_ready = False
        for _ in range(25):
            if is_port_in_use(test_port):
                port_ready = True
                break
            time.sleep(0.1)

        self.assertTrue(port_ready, f"Proxy port {test_port} was not listening")
        ok, msg = test_connection(proxy_port=test_port, target_url="http://www.google.com/generate_204", timeout=3)
        self.assertTrue(ok, f"HTTP 204 connectivity test failed through proxy port {test_port}: {msg}")

        # Step 9 & 10: Clean stop of core and restoration of system settings
        # Terminate proxy and invoke stop_proxy
        terminate_pid_safe(proxy_pid, force=True)
        self.pids_to_clean.remove(proxy_pid)

        stopped = stop_proxy(proxy_port=test_port)
        self.assertTrue(stopped, f"stop_proxy({test_port}) failed during clean stop phase")

        # Verify port is released
        time.sleep(0.2)
        self.assertFalse(is_port_in_use(test_port), f"Port {test_port} still occupied after stop_proxy")

        # Verify system proxy is disabled
        self.assertFalse(get_system_proxy_state(), "System proxy should be disabled after clean stop")


if __name__ == "__main__":
    unittest.main()
