"""
System Proxy Sub-Module
Manages Windows WinINet Internet Settings registry and triggers dynamic system-wide refresh.

Key Architectural Decisions:
1. Complete removal of destructive `atexit.register(cleanup_system_proxy)` hook.
   System proxy persists after launcher window close so background Antigravity IDE
   and proxy core processes maintain network connectivity.
2. Clean explicit API:
   - set_system_proxy(enable, proxy_server, bypass, blocking_broadcast)
   - get_system_proxy_state() -> bool
   - disable_system_proxy(blocking_broadcast) -> bool
   - cleanup_system_proxy() -> bool (backward compatibility alias, NO atexit hook)
   - get_system_proxy_details() -> dict
3. Non-blocking, thread-safe WinINet broadcast handling:
   - InternetSetOptionW is executed inside a daemon thread with bounded timeout
     to prevent window message pump freezes, thread joins, or shutdown deadlocks.
   - Ctypes function signatures are strictly typed for 64-bit / 32-bit safety.
"""

import winreg
import ctypes
import threading
from typing import Optional, Dict, Any

INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37

DEFAULT_PROXY_SERVER = "127.0.0.1:10850"
DEFAULT_BYPASS_LIST = "127.0.0.1;localhost;<local>;*.local;antigravity-unleash.goog"
REG_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

_broadcast_lock = threading.Lock()


def _notify_wininet_worker() -> None:
    """
    Executes WinINet refresh and system broadcast in a thread-safe manner.
    Wrapped in try/except to prevent unhandled ctypes errors.
    """
    with _broadcast_lock:
        try:
            wininet = ctypes.windll.Wininet
            wininet.InternetSetOptionW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.c_void_p,
                ctypes.c_uint32
            ]
            wininet.InternetSetOptionW.restype = ctypes.c_bool

            # Notify system that internet settings have changed (broadcasts WM_SETTINGCHANGE)
            wininet.InternetSetOptionW(None, INTERNET_OPTION_SETTINGS_CHANGED, None, 0)
            # Flush current process internal WinINet proxy cache
            wininet.InternetSetOptionW(None, INTERNET_OPTION_REFRESH, None, 0)
        except Exception:
            pass


def trigger_wininet_broadcast(blocking: bool = False, timeout: float = 1.0) -> None:
    """
    Triggers WinINet broadcast in a background daemon thread.
    If blocking=True, joins the thread with a strict bounded timeout to prevent hanging.
    """
    t = threading.Thread(
        target=_notify_wininet_worker,
        name="WinINetBroadcastWorker",
        daemon=True
    )
    t.start()
    if blocking:
        t.join(timeout=timeout)


def set_system_proxy(
    enable: bool = True,
    proxy_server: str = DEFAULT_PROXY_SERVER,
    bypass: str = DEFAULT_BYPASS_LIST,
    blocking_broadcast: bool = False
) -> bool:
    """
    Enable or disable Windows system proxy via WinINet registry.

    Args:
        enable: True to enable system proxy, False to disable.
        proxy_server: "host:port" string (e.g. "127.0.0.1:10850").
        bypass: Semicolon-delimited proxy bypass list.
        blocking_broadcast: If True, waits up to 1.0s for the WinINet broadcast
                           to complete. If False (default), returns immediately
                           after registry write while broadcast runs asynchronously.

    Returns:
        True if registry write succeeded, False otherwise.
    """
    try:
        # CreateKey creates the key if missing, or opens it with full write access
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY_PATH) as key:
            if enable:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, str(proxy_server))
                winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, str(bypass))
            else:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            
            # Explicitly flush hive to disk to ensure durability across sudden process exit
            try:
                winreg.FlushKey(key)
            except Exception:
                pass

        # Trigger safe WinINet broadcast
        trigger_wininet_broadcast(blocking=blocking_broadcast)
        return True
    except Exception:
        return False


def get_system_proxy_state() -> bool:
    """
    Return True if Windows system proxy is currently enabled (ProxyEnable == 1).
    Returns False if disabled or if registry cannot be read.
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "ProxyEnable")
            return bool(val == 1)
    except Exception:
        return False


def get_system_proxy_details() -> Dict[str, Any]:
    """
    Return a dictionary containing the current system proxy configuration details.
    """
    details: Dict[str, Any] = {
        "enabled": False,
        "server": "",
        "override": ""
    }
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY_PATH, 0, winreg.KEY_READ) as key:
            try:
                val, _ = winreg.QueryValueEx(key, "ProxyEnable")
                details["enabled"] = bool(val == 1)
            except FileNotFoundError:
                pass
            try:
                server, _ = winreg.QueryValueEx(key, "ProxyServer")
                details["server"] = str(server)
            except FileNotFoundError:
                pass
            try:
                override, _ = winreg.QueryValueEx(key, "ProxyOverride")
                details["override"] = str(override)
            except FileNotFoundError:
                pass
    except Exception:
        pass
    return details


def disable_system_proxy(blocking_broadcast: bool = False) -> bool:
    """
    Explicitly disables Windows system proxy via WinINet registry.
    This replaces destructive implicit atexit teardown with an explicit, controlled call.
    """
    return set_system_proxy(enable=False, blocking_broadcast=blocking_broadcast)


def cleanup_system_proxy() -> bool:
    """
    Backward-compatibility alias for disable_system_proxy().
    
    CRITICAL:
    atexit hook registration has been completely removed from this module.
    This function exists solely for backward compatibility with existing callers.
    """
    return disable_system_proxy(blocking_broadcast=False)


# CRITICAL ARCHITECTURAL DECISION:
# atexit.register(cleanup_system_proxy) is deliberately omitted.
# In accordance with Requirement R1, system proxy settings must persist
# when the launcher window closes so background Antigravity and proxy
# processes maintain full connectivity.
