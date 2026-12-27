"""
Proxy Core Sub-Module
Manages Xray core, sing-box TUN adapter, process lifecycle, routing config generation, and execution.
"""

import os
import sys
import json
import time
import socket
import subprocess
import ctypes
import re
import threading
from .config_parser import parse_link_to_outbound
from .constants import (
    BASE_DIR,
    BUNDLE_DIR,
    DATA_DIR,
    PID_FILE,
    LOG_FILE,
    TUN_LOG_FILE,
    RUNNING_XRAY_CONFIG,
    RUNNING_SINGBOX_CONFIG,
    DEFAULT_PROXY_PORT,
    DEFAULT_SOCKS_PORT,
    DIRECT_DOMAINS,
)
from .net_routing import is_vpn_active, get_physical_ip
from .proxy_config_gen import (
    build_xray_config,
    build_singbox_config,
    generate_xray_config,
    generate_singbox_tun_config,
)
from .system_proxy import set_system_proxy, disable_system_proxy
from .network_tester import is_port_in_use
from .process_daemon import (
    spawn_detached_process,
    is_pid_alive,
    terminate_pid,
    terminate_processes_by_port,
    can_bind_port,
)
from .app_launcher import launch_antigravity

TUN_PID_FILE = os.path.join(DATA_DIR, "tun.pid")
_core_lock = threading.RLock()


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _stop_pid_file(pid_path: str) -> None:
    if not os.path.exists(pid_path):
        return
    try:
        with open(pid_path, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content.isdigit():
                terminate_pid(int(content), force=True)
    except Exception:
        pass
    finally:
        try:
            if os.path.exists(pid_path):
                os.remove(pid_path)
        except Exception:
            pass


def get_xray_path(custom_path=None):
    if custom_path and os.path.exists(custom_path) and "xray" in custom_path.lower():
        return custom_path
    
    candidates = [
        os.path.join(BASE_DIR, "core", "xray.exe"),
        os.path.join(BASE_DIR, "_internal", "core", "xray.exe"),
        os.path.join(BASE_DIR, "xray.exe"),
        os.path.join(BUNDLE_DIR, "core", "xray.exe"),
        os.path.join(BUNDLE_DIR, "_internal", "core", "xray.exe"),
        os.path.join(BUNDLE_DIR, "xray.exe"),
        os.path.join(DATA_DIR, "core", "xray.exe"),
        os.path.join(DATA_DIR, "xray.exe"),
        r"D:\nekoray\core\xray.exe",
        r"C:\Program Files\nekoray\core\xray.exe"
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return "xray.exe"


def get_singbox_path(custom_path=None):
    if custom_path and os.path.exists(custom_path) and ("sing" in custom_path.lower() or "neko" in custom_path.lower()):
        return custom_path
    
    candidates = [
        os.path.join(BASE_DIR, "core", "nekobox_core.exe"),
        os.path.join(BASE_DIR, "_internal", "core", "nekobox_core.exe"),
        os.path.join(BASE_DIR, "nekobox_core.exe"),
        os.path.join(BUNDLE_DIR, "core", "nekobox_core.exe"),
        os.path.join(BUNDLE_DIR, "_internal", "core", "nekobox_core.exe"),
        os.path.join(BUNDLE_DIR, "nekobox_core.exe"),
        os.path.join(DATA_DIR, "core", "nekobox_core.exe"),
        os.path.join(DATA_DIR, "nekobox_core.exe"),
        r"D:\nekoray\nekobox_core.exe",
        r"D:\nekoray\nekoray_core.exe"
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return "nekobox_core.exe"


def is_core_running(proxy_port=10850):
    return is_port_in_use(proxy_port)


is_proxy_running = is_core_running


def stop_proxy(proxy_port=10850):
    """Cleanly disable system proxy and terminate specific proxy child processes."""
    with _core_lock:
        # 1. Safely disable system proxy
        try:
            disable_system_proxy(blocking_broadcast=True)
        except Exception:
            try:
                set_system_proxy(False, blocking_broadcast=True)
            except Exception:
                pass

        # 2. Terminate PID from PID_FILE and TUN_PID_FILE if alive
        _stop_pid_file(TUN_PID_FILE)
        _stop_pid_file(PID_FILE)

        # 3. Terminate listening processes on proxy HTTP port and SOCKS port
        socks_port = proxy_port + 1
        terminate_processes_by_port(proxy_port)
        terminate_processes_by_port(socks_port)

        # 4. Wait for port release using socket bindability probe
        for _ in range(35):  # Up to 3.5 seconds
            if can_bind_port(proxy_port) and can_bind_port(socks_port):
                break
            time.sleep(0.1)

        return can_bind_port(proxy_port) and can_bind_port(socks_port)


def start_proxy(link_url, proxy_port=10850, core_path=None, enable_tun=False, enable_system_proxy=True, direct_rules=None):
    """Generate configuration, validate it, and execute Xray core as a detached background daemon."""
    with _core_lock:
        stop_proxy(proxy_port)
        if core_path and not os.path.exists(core_path):
            return False, f"فایل اجرایی هسته (xray.exe) یافت نشد.\nمسیر جستجو: {core_path}"

        xray_bin = get_xray_path(core_path)
        if not xray_bin or not os.path.exists(xray_bin):
            return False, f"فایل اجرایی هسته (xray.exe) یافت نشد.\nمسیر جستجو: {xray_bin}"

        socks_port = proxy_port + 1
        phys_ip = get_physical_ip()

        try:
            xray_cfg = build_xray_config(
                link_url,
                proxy_port=proxy_port,
                socks_port=socks_port,
                physical_ip=phys_ip,
                direct_rules=direct_rules
            )
            with open(RUNNING_XRAY_CONFIG, "w", encoding="utf-8") as f:
                json.dump(xray_cfg, f, indent=2)
        except Exception as e:
            return False, f"خطا در ایجاد کانفیگ هسته: {e}"

        # Syntax test with xray run -test -c
        try:
            core_dir = os.path.dirname(os.path.abspath(xray_bin))
            test_run = subprocess.run(
                [xray_bin, "run", "-test", "-c", RUNNING_XRAY_CONFIG],
                cwd=core_dir,
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            if test_run.returncode != 0:
                err = (test_run.stderr or test_run.stdout or "خطای ساختاری در کانفیگ").strip()
                return False, f"کانفیگ توسط هسته Xray رد شد:\n{err}"
        except Exception:
            pass

        # Clear previous log file before start
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.write(f"=== Xray Core started at {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        except Exception:
            pass

        core_dir = os.path.dirname(os.path.abspath(xray_bin))
        cmd = [xray_bin, "run", "-c", RUNNING_XRAY_CONFIG]

        try:
            # Spawns detached process; closes log file descriptor in parent immediately
            pid = spawn_detached_process(
                cmd=cmd,
                cwd=core_dir,
                log_file=LOG_FILE
            )
            with open(PID_FILE, "w", encoding="utf-8") as f:
                f.write(str(pid))
        except Exception as e:
            return False, f"خطا در اجرای فرآیند هسته: {e}"

        # Poll for port activation and verify process survival
        opened = False
        for _ in range(25):  # Up to 5.0 seconds
            if is_port_in_use(proxy_port):
                opened = True
                break
            if not is_pid_alive(pid):
                err_msg = ""
                if os.path.exists(LOG_FILE):
                    try:
                        with open(LOG_FILE, "r", encoding="utf-8", errors="ignore") as lf:
                            lines = lf.readlines()
                            err_msg = "".join(lines[-4:]).strip()
                    except Exception:
                        pass
                return False, f"هسته فوراً متوقف شد:\n{err_msg}"
            time.sleep(0.2)

        if not opened:
            # Timeout occurred; cleanly kill hanging process to prevent zombie
            terminate_pid(pid)
            return False, f"پورت پروکسی {proxy_port} فعال نشد."

        if enable_system_proxy:
            set_system_proxy(True, f"127.0.0.1:{proxy_port}")

        if enable_tun:
            if not _is_admin():
                return True, "Proxy running (حالت TUN نیازمند اجرای برنامه با دسترسی Administrator است؛ پروکسی HTTP/SOCKS فعال شد)"
            singbox_bin = get_singbox_path()
            if not singbox_bin or not os.path.exists(singbox_bin):
                return True, f"Proxy running (فایل هسته TUN یافت نشد: {singbox_bin})"

            try:
                extra_domains = list(DIRECT_DOMAINS)
                extra_ips = []
                for rule in xray_cfg.get("routing", {}).get("rules", []):
                    for d in rule.get("domain", []):
                        if d not in extra_domains:
                            extra_domains.append(d)
                    for ip in rule.get("ip", []):
                        if ip not in extra_ips:
                            extra_ips.append(ip)
                sb_cfg = build_singbox_config(
                    xray_socks_port=socks_port,
                    direct_domains=extra_domains,
                    direct_ips=extra_ips
                )
                with open(RUNNING_SINGBOX_CONFIG, "w", encoding="utf-8") as f:
                    json.dump(sb_cfg, f, indent=2)

                sb_dir = os.path.dirname(os.path.abspath(singbox_bin))
                sb_check = subprocess.run(
                    [singbox_bin, "check", "-c", RUNNING_SINGBOX_CONFIG],
                    cwd=sb_dir,
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                if sb_check.returncode == 0:
                    try:
                        with open(TUN_LOG_FILE, "w", encoding="utf-8") as f:
                            f.write(f"=== Sing-box TUN started at {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
                    except Exception:
                        pass
                    tun_pid = spawn_detached_process(
                        cmd=[singbox_bin, "run", "-c", RUNNING_SINGBOX_CONFIG],
                        cwd=sb_dir,
                        log_file=TUN_LOG_FILE
                    )
                    with open(TUN_PID_FILE, "w", encoding="utf-8") as f:
                        f.write(str(tun_pid))
                else:
                    return True, f"Proxy running (خطا در کانفیگ TUN: {(sb_check.stderr or sb_check.stdout).strip()})"
            except Exception as e:
                return True, f"Proxy running (خطا در راه‌اندازی TUN: {e})"

        return True, "Proxy running"


__all__ = [
    "get_xray_path",
    "get_singbox_path",
    "is_vpn_active",
    "get_physical_ip",
    "generate_xray_config",
    "generate_singbox_tun_config",
    "build_xray_config",
    "build_singbox_config",
    "is_core_running",
    "is_proxy_running",
    "stop_proxy",
    "start_proxy",
    "BASE_DIR",
    "BUNDLE_DIR",
    "DATA_DIR",
    "PID_FILE",
    "LOG_FILE",
    "RUNNING_XRAY_CONFIG",
    "RUNNING_SINGBOX_CONFIG",
]
