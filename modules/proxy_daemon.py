"""
Proxy Daemon Sub-Module (M1/M2 Facade)
Encapsulates high-level Xray/Sing-box daemon lifecycle management.
"""

import os
from . import proxy_core
from .proxy_core import (
    stop_proxy,
    is_core_running,
    is_core_running as is_proxy_running,
    get_xray_path,
    get_singbox_path,
    PID_FILE,
    LOG_FILE,
    RUNNING_XRAY_CONFIG,
    RUNNING_SINGBOX_CONFIG,
)


def start_proxy(link_url, proxy_port=10850, core_path=None, enable_tun=False, enable_system_proxy=True, direct_rules=None):
    """
    High-level daemon starter.
    Resolves Xray core binary via get_xray_path and invokes proxy_core.
    """
    # Call module-level get_xray_path so any mock.patch on modules.proxy_daemon.get_xray_path is respected
    xray_bin = get_xray_path(core_path)
    if not xray_bin or not os.path.exists(xray_bin):
        return False, f"فایل اجرایی هسته (xray.exe) یافت نشد.\nمسیر جستجو: {xray_bin}"

    return proxy_core.start_proxy(
        link_url=link_url,
        proxy_port=proxy_port,
        core_path=xray_bin,
        enable_tun=enable_tun,
        enable_system_proxy=enable_system_proxy,
        direct_rules=direct_rules
    )


__all__ = [
    "start_proxy",
    "stop_proxy",
    "is_core_running",
    "is_proxy_running",
    "get_xray_path",
    "get_singbox_path",
    "PID_FILE",
    "LOG_FILE",
    "RUNNING_XRAY_CONFIG",
    "RUNNING_SINGBOX_CONFIG",
]
