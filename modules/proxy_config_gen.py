"""
Proxy Configuration Generator Sub-Module (modules/proxy_config_gen.py)
Generates complete JSON configuration objects for Xray core and Sing-box TUN engine.
"""

import ipaddress
import re
from typing import Optional, Dict, Any, List
from .config_parser import parse_link_to_outbound
from .constants import (
    DEFAULT_PROXY_PORT,
    DEFAULT_SOCKS_PORT,
    DEV_PROCESSES,
    DIRECT_DOMAINS,
    TUN_INTERFACE_NAME,
    TUN_IPV4_ADDRESS,
)


def build_xray_config(
    link_url: str,
    proxy_port: int = DEFAULT_PROXY_PORT,
    socks_port: int = DEFAULT_SOCKS_PORT,
    physical_ip: Optional[str] = None
) -> Dict[str, Any]:
    """
    Builds the complete Xray JSON configuration dictionary from a proxy link URL.
    
    Args:
        link_url: VLESS, VMess, Trojan, or Shadowsocks subscription/share URL
        proxy_port: HTTP inbound port (default: 10850)
        socks_port: SOCKS5 inbound port (default: 10851)
        physical_ip: Optional physical IPv4 address for socket binding / VPN bypass
        
    Returns:
        dict: Complete Xray JSON configuration ready for serialization
    """
    outbound = parse_link_to_outbound(link_url, physical_ip=physical_ip)

    server_address = ""
    try:
        if outbound["protocol"] in ("vless", "vmess"):
            server_address = outbound["settings"]["vnext"][0]["address"]
        elif outbound["protocol"] in ("trojan", "shadowsocks"):
            server_address = outbound["settings"]["servers"][0]["address"]
    except Exception:
        pass

    direct_domains = ["antigravity-unleash.goog", "localhost", "127.0.0.1"]
    direct_ips = []
    if server_address:
        clean_addr = server_address.strip("[]")
        try:
            ipaddress.ip_address(clean_addr)
            direct_ips.append(clean_addr)
        except ValueError:
            direct_domains.append(server_address)

    routing_rules = [
        {
            "type": "field",
            "outboundTag": "direct",
            "domain": direct_domains
        }
    ]
    if direct_ips:
        routing_rules.append({
            "type": "field",
            "outboundTag": "direct",
            "ip": direct_ips
        })

    config = {
        "log": {
            "loglevel": "warning"
        },
        "inbounds": [
            {
                "tag": "http-in",
                "port": proxy_port,
                "listen": "127.0.0.1",
                "protocol": "http"
            },
            {
                "tag": "socks-in",
                "port": socks_port,
                "listen": "127.0.0.1",
                "protocol": "socks",
                "settings": {
                    "udp": True
                }
            }
        ],
        "outbounds": [
            outbound,
            {
                "tag": "direct",
                "protocol": "freedom"
            }
        ],
        "routing": {
            "domainStrategy": "AsIs",
            "rules": routing_rules
        }
    }
    return config


def build_singbox_config(
    xray_socks_port: int = DEFAULT_SOCKS_PORT,
    interface_name: str = TUN_INTERFACE_NAME,
    inet4_address: str = TUN_IPV4_ADDRESS,
    dev_processes: Optional[List[str]] = None,
    direct_domains: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Builds the complete Sing-box TUN configuration dictionary.
    
    Args:
        xray_socks_port: Upstream SOCKS5 port (default: 10851)
        interface_name: Wintun virtual adapter name (default: "antigravity-tun")
        inet4_address: Virtual IPv4 subnet allocation (default: "172.20.0.1/28")
        dev_processes: List of executable names routed through proxy
        direct_domains: List of domains routed directly
        
    Returns:
        dict: Complete Sing-box TUN JSON configuration ready for serialization
    """
    procs = dev_processes if dev_processes is not None else list(DEV_PROCESSES)
    domains = direct_domains if direct_domains is not None else list(DIRECT_DOMAINS)

    return {
        "log": {"level": "warn"},
        "dns": {
            "servers": [
                {
                    "tag": "dns-remote",
                    "address": "tcp://8.8.8.8",
                    "detour": "xray-socks"
                },
                {
                    "tag": "dns-direct",
                    "address": "local",
                    "detour": "direct"
                }
            ],
            "rules": [
                {
                    "domain": domains,
                    "server": "dns-direct"
                },
                {
                    "process_name": procs,
                    "server": "dns-remote"
                },
                {
                    "outbound": "any",
                    "server": "dns-direct"
                }
            ]
        },
        "inbounds": [
            {
                "type": "tun",
                "tag": "tun-in",
                "interface_name": interface_name,
                "inet4_address": inet4_address,
                "auto_route": True,
                "strict_route": False,
                "stack": "system",
                "sniff": True
            }
        ],
        "outbounds": [
            {
                "type": "socks",
                "tag": "xray-socks",
                "server": "127.0.0.1",
                "server_port": xray_socks_port
            },
            {
                "type": "direct",
                "tag": "direct"
            },
            {
                "type": "dns",
                "tag": "dns-out"
            }
        ],
        "route": {
            "auto_detect_interface": True,
            "final": "direct",
            "rules": [
                {
                    "protocol": "dns",
                    "outbound": "dns-out"
                },
                {
                    "domain": ["antigravity-unleash.goog", "domain:antigravity-unleash.goog"],
                    "outbound": "direct"
                },
                {
                    "domain": domains,
                    "outbound": "direct"
                },
                {
                    "process_name": procs,
                    "outbound": "xray-socks"
                }
            ]
        }
    }


# Backward compatibility aliases
generate_xray_config = build_xray_config
generate_singbox_tun_config = build_singbox_config

__all__ = [
    "build_xray_config",
    "build_singbox_config",
    "generate_xray_config",
    "generate_singbox_tun_config",
]
