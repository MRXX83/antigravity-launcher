"""
Antigravity Application Launcher Sub-Module
Handles Antigravity IDE execution with decoupled process detachment,
Chromium/Electron proxy flags, and network proxy environment configuration.
"""

import os
import sys
from typing import Tuple, Optional
from .system_proxy import set_system_proxy
from .process_daemon import spawn_detached_process


def launch_antigravity(
    antigravity_path: str,
    with_proxy: bool = True,
    proxy_port: int = 10850,
    enable_tun: bool = False,
    enable_system_proxy: bool = True
) -> Tuple[bool, str]:
    """
    Launch Antigravity IDE as a fully detached process decoupled from the launcher window.
    
    Args:
        antigravity_path: Path to Antigravity.exe
        with_proxy: If True, attach Chromium proxy flags and environment variables
        proxy_port: Local proxy HTTP port
        enable_tun: Whether TUN mode is active (forward-compatibility)
        enable_system_proxy: Whether to ensure Windows system proxy is enabled
        
    Returns:
        tuple[bool, str]: (success, status_message)
    """
    if not antigravity_path or not os.path.exists(antigravity_path):
        return False, f"فایل اجرایی Antigravity در مسیر مشخص شده یافت نشد: {antigravity_path}"

    abs_path = os.path.abspath(antigravity_path)
    app_dir = os.path.dirname(abs_path)
    cmd = [abs_path]
    env = os.environ.copy()

    # Prevent Electron from launching as a Node CLI process
    env.pop("ELECTRON_RUN_AS_NODE", None)

    if with_proxy:
        if enable_system_proxy:
            set_system_proxy(True, f"127.0.0.1:{proxy_port}")

        socks_port = proxy_port + 1
        proxy_url = f"http://127.0.0.1:{proxy_port}"
        socks_url = f"socks5://127.0.0.1:{socks_port}"

        # Chromium / Electron network flags
        cmd.append(f"--proxy-server={proxy_url}")
        cmd.append("--proxy-bypass-list=127.0.0.1;localhost;<local>;*.local;antigravity-unleash.goog")
        cmd.append("--disable-features=BlockInsecurePrivateNetworkRequests")

        # Environment variables for Go language_server.exe, Python, Node, Git, cURL, gRPC
        env["HTTP_PROXY"] = proxy_url
        env["HTTPS_PROXY"] = proxy_url
        env["ALL_PROXY"] = socks_url
        env["GRPC_PROXY"] = proxy_url
        env["http_proxy"] = proxy_url
        env["https_proxy"] = proxy_url
        env["all_proxy"] = socks_url
        env["grpc_proxy"] = proxy_url
        env["NO_PROXY"] = "localhost,127.0.0.1,::1,antigravity-unleash.goog"
        env["no_proxy"] = "localhost,127.0.0.1,::1,antigravity-unleash.goog"

    try:
        pid = spawn_detached_process(
            cmd=cmd,
            cwd=app_dir,
            env=env,
            log_file=None  # Full stream isolation to DEVNULL
        )
        if pid > 0:
            return True, "Launched successfully"
        return False, "Failed to obtain child process PID from detachment engine"
    except Exception as e:
        return False, f"خطا در اجرای Antigravity: {e}"
