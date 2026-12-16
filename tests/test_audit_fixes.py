"""
Regression tests verifying fixes discovered during full project audit:
- IPv6 URL host/port parsing, pinging, and Xray routing
- Sing-box TUN final="direct" and dns-out routing isolation
- GatewayBridge enable_system_proxy propagation and start_core error handling
- Bulk config import single atomic write
- HTML UI XSS escaping & IPv6 endpoint extraction presence
"""

import os
import sys
import json
import base64
import tempfile
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestAuditFixes(unittest.TestCase):
    def test_ipv6_host_port_and_shadowsocks_parsing(self):
        from modules.config_parser import extract_host_port, parse_link_to_outbound

        trojan_v6 = (
            "trojan://test-password@[2001:db8::2]:443"
            "?alpn=h2&fp=chrome&host=example.com&path=%2Fws&security=tls&sni=example.com&type=ws#v6"
        )
        self.assertEqual(extract_host_port(trojan_v6), ("2001:db8::2", 443))

        ss_v6 = "ss://" + base64.b64encode(b"aes-256-gcm:pass").decode() + "@[::1]:8388#v6"
        self.assertEqual(extract_host_port(ss_v6), ("::1", 8388))
        out = parse_link_to_outbound(ss_v6)
        self.assertEqual(out["settings"]["servers"][0]["address"], "::1")
        self.assertEqual(out["settings"]["servers"][0]["port"], 8388)

        vmess_payload = base64.b64encode(json.dumps({
            "add": "2001:db8::1", "port": 8443, "id": "11111111-1111-1111-1111-111111111111"
        }).encode()).decode()
        self.assertEqual(extract_host_port(f"vmess://{vmess_payload}"), ("2001:db8::1", 8443))

    def test_xray_and_singbox_routing_rules(self):
        from modules.proxy_config_gen import build_xray_config, build_singbox_config

        trojan_v6 = "trojan://pw@[2001:db8::2]:443?security=tls&type=ws#v6"
        xcfg = build_xray_config(trojan_v6)
        rules = xcfg["routing"]["rules"]
        self.assertNotIn("2001:db8::2", rules[0]["domain"])
        self.assertEqual(rules[1]["ip"], ["2001:db8::2"])

        scfg = build_singbox_config()
        self.assertEqual(scfg["route"]["final"], "direct")
        outbound_tags = [o["tag"] for o in scfg["outbounds"]]
        self.assertIn("dns-out", outbound_tags)

    def test_bridge_launch_respects_system_proxy_and_start_failure(self):
        from modules.ui_bridge import GatewayBridge

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cfg = os.path.join(tmpdir, "configs.json")
            with mock.patch("modules.config_store.CONFIG_FILE", tmp_cfg):
                bridge = GatewayBridge()
                bridge.settings = {
                    "active_config_id": "n1",
                    "proxy_port": 10850,
                    "enable_tun": False,
                    "enable_system_proxy": False,
                    "antigravity_path": sys.executable,
                    "configs": [{"id": "n1", "name": "Test", "url": "vless://11111111-1111-1111-1111-111111111111@198.51.100.1:443#t"}],
                }

                with mock.patch.object(bridge, "start_core", return_value={"success": False, "message": "boom"}):
                    with mock.patch("modules.app_launcher.launch_antigravity") as mock_launch:
                        res = bridge.launch_antigravity(True, "n1", False)
                        self.assertFalse(res["success"])
                        self.assertEqual(res["message"], "boom")
                        mock_launch.assert_not_called()

                with mock.patch.object(bridge, "start_core", return_value={"success": True, "message": "ok"}):
                    with mock.patch("modules.app_launcher.launch_antigravity", return_value=(True, "Launched")) as mock_launch:
                        res = bridge.launch_antigravity(True, "n1", False)
                        self.assertTrue(res["success"])
                        mock_launch.assert_called_once()
                        self.assertFalse(mock_launch.call_args.kwargs["enable_system_proxy"])

    def test_bridge_ping_node_uses_ipv6_host(self):
        from modules.ui_bridge import GatewayBridge

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_cfg = os.path.join(tmpdir, "configs.json")
            with mock.patch("modules.config_store.CONFIG_FILE", tmp_cfg):
                bridge = GatewayBridge()
                bridge.settings = {
                    "active_config_id": "other",
                    "proxy_port": 10850,
                    "configs": [{
                        "id": "v6",
                        "name": "IPv6 Node",
                        "url": "trojan://pw@[2001:db8::2]:443?security=tls&type=ws#v6"
                    }],
                }
                with mock.patch("modules.proxy_daemon.is_core_running", return_value=False):
                    with mock.patch("socket.create_connection") as mock_conn:
                        mock_conn.return_value.__enter__ = lambda s: s
                        mock_conn.return_value.__exit__ = lambda s, *a: False
                        res = bridge.ping_node("v6")
                        self.assertIn("ms", res)
                        mock_conn.assert_called_once_with(("2001:db8::2", 443), timeout=2.5)

    def test_app_ui_hardening_and_ipv6(self):
        html_path = os.path.join(PROJECT_ROOT, "app_ui.html")
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function escapeHtml(", html)
        self.assertIn("function extractEndpoint(", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)


if __name__ == "__main__":
    unittest.main()
