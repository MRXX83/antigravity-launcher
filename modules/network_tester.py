"""
Network Tester Sub-Module
Tests connectivity through local proxy to Google generate_204 and Google OAuth token endpoints.
"""

import time
import socket
import urllib.parse
import urllib.request
import urllib.error

def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0

def test_connection(proxy_port=10850, target_url="http://www.google.com/generate_204", timeout=5):
    """Test standard HTTP connectivity to Google."""
    if not is_port_in_use(proxy_port):
        return False, "پورت پروکسی فعال نیست"

    proxy_handler = urllib.request.ProxyHandler({
        "http": f"http://127.0.0.1:{proxy_port}",
        "https": f"http://127.0.0.1:{proxy_port}"
    })
    opener = urllib.request.build_opener(proxy_handler)

    req = urllib.request.Request(
        target_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )

    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout) as resp:
            latency = int((time.time() - t0) * 1000)
            if resp.status in (200, 204, 301, 302):
                return True, f"OK ({latency} ms)"
            return True, f"Status {resp.status} ({latency} ms)"
    except urllib.error.HTTPError as e:
        latency = int((time.time() - t0) * 1000)
        if e.code in (400, 404):
            return True, f"HTTP {e.code} ({latency} ms)"
        return True, f"HTTP {e.code} ({latency} ms)"
    except Exception as e:
        return False, str(e)

def test_oauth_token(proxy_port=10850, timeout=5):
    """Specifically verifies whether Google OAuth token POST handshake reaches Google cleanly."""
    if not is_port_in_use(proxy_port):
        return False, "پورت غیرفعال"

    proxy_handler = urllib.request.ProxyHandler({
        "http": f"http://127.0.0.1:{proxy_port}",
        "https": f"http://127.0.0.1:{proxy_port}"
    })
    opener = urllib.request.build_opener(proxy_handler)
    data = urllib.parse.urlencode({"grant_type": "authorization_code", "client_id": "test"}).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Mozilla/5.0"}
    )
    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout) as resp:
            latency = int((time.time() - t0) * 1000)
            return True, f"OK ({latency} ms)"
    except urllib.error.HTTPError as e:
        latency = int((time.time() - t0) * 1000)
        # 400 Bad Request proves TLS + TCP + HTTP POST reached Google cleanly!
        if e.code == 400:
            return True, f"OK ({latency} ms)"
        return True, f"HTTP {e.code} ({latency} ms)"
    except Exception as e:
        return False, f"EOF/Reset: {str(e)[:30]}"

def test_connection_full(proxy_port=10850, timeout=5):
    """Runs combined diagnostic test returning (ok_204, msg_204, ok_oauth, msg_oauth)."""
    if not is_port_in_use(proxy_port):
        return False, "غیرفعال", False, "غیرفعال"
    ok_204, msg_204 = test_connection(proxy_port, target_url="http://www.google.com/generate_204", timeout=timeout)
    ok_oauth, msg_oauth = test_oauth_token(proxy_port, timeout=timeout)
    return ok_204, msg_204, ok_oauth, msg_oauth
