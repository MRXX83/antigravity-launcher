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


def _classify_direct_rules(direct_rules: Optional[List[str]]):
    """Split user direct rules into (domains, ips) lists for Xray/Sing-box."""
    domains: List[str] = []
    ips: List[str] = []
    for raw in (direct_rules or []):
        item = str(raw or "").strip().strip('"').strip("'").strip()
        if not item:
            continue
        low = item.lower()
        if low.startswith("geoip:"):
            if item not in ips:
                ips.append(item)
            continue
        if low.startswith(("domain:", "full:", "regexp:", "geosite:", "keyword:")):
            if item not in domains:
                domains.append(item)
            continue
        clean = item.strip("[]")
        try:
            ipaddress.ip_address(clean)
            if clean not in ips:
                ips.append(clean)
            continue
        except ValueError:
            pass
        try:
            net = str(ipaddress.ip_network(clean, strict=False))
            if net not in ips:
                ips.append(net)
            continue
        except ValueError:
            pass
        if item not in domains:
            domains.append(item)
    return domains, ips


def build_xray_config(
    link_url: str,
    proxy_port: int = DEFAULT_PROXY_PORT,
    socks_port: int = DEFAULT_SOCKS_PORT,
    physical_ip: Optional[str] = None,
    direct_rules: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Builds the complete Xray JSON configuration dictionary from a proxy link URL.
    
    Args:
        link_url: VLESS, VMess, Trojan, or Shadowsocks subscription/share URL
        proxy_port: HTTP inbound port (default: 10850)
        socks_port: SOCKS5 inbound port (default: 10851)
        physical_ip: Optional physical IPv4 address for socket binding / VPN bypass
        direct_rules: Optional user-defined direct domains/IPs/CIDRs
        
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

    extra_domains, extra_ips = _classify_direct_rules(direct_rules)
    for d in extra_domains:
        if d not in direct_domains:
            direct_domains.append(d)
    for ip in extra_ips:
        if ip not in direct_ips:
            direct_ips.append(ip)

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
    direct_domains: Optional[List[str]] = None,
    direct_ips: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Builds the complete Sing-box TUN configuration dictionary.
    
    Args:
        xray_socks_port: Upstream SOCKS5 port (default: 10851)
        interface_name: Wintun virtual adapter name (default: "antigravity-tun")
        inet4_address: Virtual IPv4 subnet allocation (default: "172.20.0.1/28")
        dev_processes: List of executable names routed through proxy
        direct_domains: List of domains routed directly
        direct_ips: Optional list of IPs/CIDRs routed directly
        
    Returns:
        dict: Complete Sing-box TUN JSON configuration ready for serialization
    """
    procs = dev_processes if dev_processes is not None else list(DEV_PROCESSES)
    raw_domains = direct_domains if direct_domains is not None else list(DIRECT_DOMAINS)
    domains = []
    suffixes = []
    for d in raw_domains:
        ds = str(d).strip()
        if not ds or ds.lower().startswith(("geosite:", "regexp:", "keyword:")):
            continue
        if ds.lower().startswith("domain:"):
            val = ds.split(":", 1)[1].strip()
            if val and val not in suffixes:
                suffixes.append(val)
        elif ds.lower().startswith("full:"):
            val = ds.split(":", 1)[1].strip()
            if val and val not in domains:
                domains.append(val)
        elif ds not in domains:
            domains.append(ds)

    ip_cidrs = []
    for raw_ip in (direct_ips or []):
        ips = str(raw_ip).strip().strip("[]")
        if not ips or ips.lower().startswith("geoip:"):
            continue
        try:
            ip_obj = ipaddress.ip_address(ips)
            cidr = f"{ips}/32" if ip_obj.version == 4 else f"{ips}/128"
            if cidr not in ip_cidrs:
                ip_cidrs.append(cidr)
            continue
        except ValueError:
            pass
        try:
            net = str(ipaddress.ip_network(ips, strict=False))
            if net not in ip_cidrs:
                ip_cidrs.append(net)
        except ValueError:
            pass

    dns_rules = []
    if domains or suffixes:
        rule_obj: Dict[str, Any] = {"server": "dns-direct"}
        if domains:
            rule_obj["domain"] = domains
        if suffixes:
            rule_obj["domain_suffix"] = suffixes
        dns_rules.append(rule_obj)
    dns_rules.extend([
        {
            "process_name": procs,
            "server": "dns-remote"
        },
        {
            "outbound": "any",
            "server": "dns-direct"
        }
    ])

    route_rules: List[Dict[str, Any]] = [
        {
            "protocol": "dns",
            "outbound": "dns-out"
        },
        {
            "domain": ["antigravity-unleash.goog", "domain:antigravity-unleash.goog"],
            "outbound": "direct"
        },
    ]
    if domains or suffixes:
        rd_rule: Dict[str, Any] = {"outbound": "direct"}
        if domains:
            rd_rule["domain"] = domains
        if suffixes:
            rd_rule["domain_suffix"] = suffixes
        route_rules.append(rd_rule)
    if ip_cidrs:
        route_rules.append({
            "ip_cidr": ip_cidrs,
            "outbound": "direct"
        })
    route_rules.append({
        "process_name": procs,
        "outbound": "xray-socks"
    })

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
            "rules": dns_rules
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
            "rules": route_rules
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
