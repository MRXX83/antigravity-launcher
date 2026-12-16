"""
Network Routing Sub-Module (modules/net_routing.py)
Detects active VPN/TUN adapters, inspects network interfaces, and discovers
physical IPv4 addresses for adapter bypass.
"""

import subprocess
import re
from typing import Optional, List
from .constants import TUN_INTERFACE_NAME

# Regex pattern matching active VPN / virtual TUN adapter names
VPN_ADAPTER_PATTERN = re.compile(
    r'(OpenVPN|TAP|WireGuard|WARP|' + re.escape(TUN_INTERFACE_NAME) + r'|Wintun)',
    re.IGNORECASE
)

# Common VPN keywords in interface description / name to exclude from physical IP search
EXCLUDED_INTERFACE_KEYWORDS = [
    'openvpn', 'tap', 'tun', 'wireguard', 'warp', 'wintun', 'loopback', 'hyper-v', 'virtualbox', 'vmware'
]


def is_vpn_active() -> bool:
    """
    Detect if an active OpenVPN/TUN adapter is connected using fast netsh (approx 0.04s).
    Returns True if any connected network interface matches known VPN/TUN drivers.
    """
    try:
        out = subprocess.check_output(
            ['netsh', 'interface', 'ipv4', 'show', 'interfaces'],
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode('utf-8', errors='ignore')
        for line in out.splitlines():
            if 'connected' in line.lower():
                if VPN_ADAPTER_PATTERN.search(line):
                    return True
    except Exception:
        pass
    return False


def get_physical_ip() -> Optional[str]:
    """
    Detect local physical IPv4 to bypass active OpenVPN/TUN adapters if present.
    Performs 100% offline inspection using netsh interface ipv4 show addresses.
    Returns the physical IPv4 string if a VPN is active, otherwise None.
    """
    if not is_vpn_active():
        return None

    try:
        out = subprocess.check_output(
            ['netsh', 'interface', 'ipv4', 'show', 'addresses'],
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode('utf-8', errors='ignore')

        current_interface = ''
        current_ip = ''

        for line in out.splitlines():
            line_str = line.strip()
            # Match English, Persian, and multilingual header lines
            if line.startswith('Configuration for interface') or 'پیکربندی برای رابط' in line:
                current_interface = line
                current_ip = ''
            elif 'IP Address' in line or 'آدرس IP' in line:
                parts = line.split(':')
                if len(parts) >= 2:
                    current_ip = parts[1].strip()
            elif 'Default Gateway' in line or 'گیت‌وی پیش‌فرض' in line:
                if current_ip and not any(kw in current_interface.lower() for kw in EXCLUDED_INTERFACE_KEYWORDS):
                    # Reject loopback and APIPA addresses
                    if not current_ip.startswith('127.') and not current_ip.startswith('169.254.'):
                        return current_ip
    except Exception:
        pass
    return None


__all__ = [
    "is_vpn_active",
    "get_physical_ip",
    "VPN_ADAPTER_PATTERN",
    "EXCLUDED_INTERFACE_KEYWORDS",
]
