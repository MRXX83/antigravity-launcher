"""
Config Parser Sub-Module
Parses, sanitizes, and normalizes proxy configurations (VLESS, VMess, Trojan, Shadowsocks)
into standard Xray / sing-box outbound specifications.
"""

import re
import json
import base64
import urllib.parse

def clean_config_url(raw_url):
    """Strip wrappers, markdown quotes, newlines, zero-width spaces, and trailing junk."""
    if not raw_url:
        return ""
    url = raw_url.strip()
    # Strip zero-width chars, non-printable chars, and RTL/LTR marks
    url = re.sub(r"[\u200b-\u200f\ufeff\u202a-\u202e]", "", url)
    # Strip markdown backticks, quotes, braces, parentheses, angles
    url = re.sub(r"^[`'\"<\(\{\[]+", "", url)
    url = re.sub(r"[`'\"<>\)\}\]]+$", "", url)
    return url.strip()

def extract_remark(url):
    """Extract human-readable tag/remark from #fragment or build a clean fallback."""
    cleaned = clean_config_url(url)
    if "#" in cleaned:
        try:
            frag = cleaned.split("#", 1)[1].strip()
            decoded = urllib.parse.unquote(frag)
            if decoded:
                return decoded
        except Exception:
            pass

    try:
        parsed = urllib.parse.urlparse(cleaned)
        proto = parsed.scheme.upper()
        host = parsed.hostname or "Server"
        port = parsed.port or 443
        return f"{proto} ({host}:{port})"
    except Exception:
        return "Proxy Node"

def extract_all_links(text):
    """Extract all valid proxy links from raw text, clipboard dump, or subscription."""
    if not text:
        return []
    pattern = r"(vless://[^\s\"'<>]+|trojan://[^\s\"'<>]+|vmess://[^\s\"'<>]+|ss://[^\s\"'<>]+)"
    matches = re.findall(pattern, text, re.IGNORECASE)
    cleaned = []
    for m in matches:
        c = clean_config_url(m)
        if c and c not in cleaned:
            cleaned.append(c)
    return cleaned

def _split_host_port(server_part):
    """Split host:port safely supporting bracketed IPv6 addresses like [::1]:8388."""
    host_str, port_str = server_part.strip().rsplit(":", 1)
    if host_str.startswith("[") and host_str.endswith("]"):
        host_str = host_str[1:-1]
    return host_str, int(port_str)


def extract_host_port(url):
    """Extract (hostname, port) from VLESS, Trojan, VMess, or Shadowsocks URLs including IPv6."""
    cleaned = clean_config_url(url)
    if not cleaned:
        return None
    low = cleaned.lower()
    try:
        if low.startswith("vmess://"):
            decoded = decode_base64_flexible(cleaned[8:])
            data = json.loads(decoded)
            host = str(data.get("add") or "").strip().strip("[]")
            port = int(data.get("port") or 443)
            return (host, port) if host else None
        if low.startswith("ss://"):
            raw = cleaned[5:].split("#", 1)[0].split("?", 1)[0]
            if "@" in raw:
                _, server_part = raw.split("@", 1)
            else:
                decoded = decode_base64_flexible(raw)
                _, server_part = decoded.split("@", 1)
            return _split_host_port(server_part)
        parsed = urllib.parse.urlparse(cleaned)
        host = parsed.hostname
        if host:
            return host, int(parsed.port or 443)
    except Exception:
        pass
    return None


def decode_base64_flexible(b64_str):
    """Safely decode base64 string handling missing padding and URL-safe characters."""
    clean = b64_str.strip().replace("-", "+").replace("_", "/")
    padded = clean + "=" * (-len(clean) % 4)
    return base64.b64decode(padded).decode("utf-8", errors="ignore")

def parse_link_to_outbound(url, physical_ip=None):
    """
    Parse a VLESS, VMess, Trojan, or Shadowsocks URL into an Xray outbound dictionary.
    Raises ValueError with a clear, localized message on failure.
    """
    url = clean_config_url(url)
    if not url:
        raise ValueError("آدرس کانفیگ خالی است.")

    if url.startswith("vless://"):
        return _parse_vless(url, physical_ip)
    elif url.startswith("trojan://"):
        return _parse_trojan(url, physical_ip)
    elif url.startswith("vmess://"):
        return _parse_vmess(url, physical_ip)
    elif url.startswith("ss://"):
        return _parse_shadowsocks(url, physical_ip)
    else:
        raise ValueError(f"پروتکل نامعتبر است. فرمت‌های پشتیبانی‌شده: vless://, trojan://, vmess://, ss://")

def _parse_vless(url, physical_ip=None):
    parsed = urllib.parse.urlparse(url)
    uuid = parsed.username
    server = parsed.hostname
    port = parsed.port or 443

    if not uuid:
        raise ValueError("کانفیگ VLESS فاقد شناسه UUID است.")
    if not server:
        raise ValueError("کانفیگ VLESS فاقد آدرس سرور (Host/IP) است.")

    qs = urllib.parse.parse_qs(parsed.query)

    security = qs.get("security", [""])[0].lower()
    sni = qs.get("sni", [server])[0]
    fp = qs.get("fp", ["chrome"])[0]
    net_type = qs.get("type", ["tcp"])[0].lower()
    host = qs.get("host", [""])[0]
    raw_path = urllib.parse.unquote(qs.get("path", ["/"])[0])
    flow = qs.get("flow", [""])[0]
    service_name = qs.get("serviceName", [""])[0] or qs.get("servicename", [""])[0]

    outbound = {
        "tag": "proxy",
        "protocol": "vless",
        "settings": {
            "vnext": [{
                "address": server,
                "port": port,
                "users": [{
                    "id": uuid,
                    "encryption": "none",
                    "flow": flow
                }]
            }]
        },
        "streamSettings": {
            "network": net_type
        }
    }
    if physical_ip:
        outbound["sendThrough"] = physical_ip

    if security == "reality":
        pbk = qs.get("pbk", [""])[0]
        sid = qs.get("sid", [""])[0]
        spx = urllib.parse.unquote(qs.get("spx", [""])[0])
        outbound["streamSettings"]["security"] = "reality"
        outbound["streamSettings"]["realitySettings"] = {
            "show": False,
            "fingerprint": fp or "chrome",
            "serverName": sni or server,
            "publicKey": pbk,
            "shortId": sid,
            "spiderX": spx
        }
    elif security == "tls":
        alpn_raw = qs.get("alpn", [""])[0]
        allow_insecure = qs.get("allowInsecure", ["0"])[0] in ("1", "true", "True") or qs.get("insecure", ["0"])[0] in ("1", "true", "True")
        tls_cfg = {
            "serverName": sni or host or server,
            "fingerprint": fp or "chrome"
        }
        if allow_insecure:
            tls_cfg["allowInsecure"] = True
        if alpn_raw:
            tls_cfg["alpn"] = [a.strip() for a in alpn_raw.split(",") if a.strip()]
        outbound["streamSettings"]["security"] = "tls"
        outbound["streamSettings"]["tlsSettings"] = tls_cfg

    if net_type == "ws":
        clean_path = re.sub(r"\?ed=\d+.*", "", raw_path) or "/"
        ws_settings = {"path": clean_path}
        if host or sni:
            ws_settings["headers"] = {"Host": host or sni}
        outbound["streamSettings"]["wsSettings"] = ws_settings
    elif net_type == "grpc":
        outbound["streamSettings"]["grpcSettings"] = {
            "serviceName": service_name,
            "multiMode": False
        }

    return outbound

def _parse_trojan(url, physical_ip=None):
    parsed = urllib.parse.urlparse(url)
    raw_userinfo = parsed.netloc.split("@")[0] if "@" in parsed.netloc else (parsed.username or "")
    password = urllib.parse.unquote(raw_userinfo)
    server = parsed.hostname
    port = parsed.port or 443

    if not password:
        raise ValueError("کانفیگ Trojan فاقد پسورد است.")
    if not server:
        raise ValueError("کانفیگ Trojan فاقد آدرس سرور است.")

    qs = urllib.parse.parse_qs(parsed.query)
    security = qs.get("security", ["tls"])[0].lower()
    host = qs.get("host", [""])[0]
    sni = qs.get("sni", [host or server])[0]
    fp = qs.get("fp", ["chrome"])[0]
    alpn_raw = qs.get("alpn", [""])[0]
    flow = qs.get("flow", [""])[0]
    allow_insecure = qs.get("allowInsecure", ["0"])[0] in ("1", "true", "True") or qs.get("insecure", ["0"])[0] in ("1", "true", "True")
    net_type = qs.get("type", ["tcp"])[0].lower()
    raw_path = urllib.parse.unquote(qs.get("path", ["/"])[0])
    service_name = qs.get("serviceName", [""])[0] or qs.get("servicename", [""])[0]

    server_obj = {
        "address": server,
        "port": port,
        "password": password
    }
    if flow:
        server_obj["flow"] = flow

    outbound = {
        "tag": "proxy",
        "protocol": "trojan",
        "settings": {
            "servers": [server_obj]
        },
        "streamSettings": {
            "network": net_type
        }
    }
    if physical_ip:
        outbound["sendThrough"] = physical_ip

    if security == "reality":
        pbk = qs.get("pbk", [""])[0]
        sid = qs.get("sid", [""])[0]
        spx = urllib.parse.unquote(qs.get("spx", [""])[0])
        outbound["streamSettings"]["security"] = "reality"
        outbound["streamSettings"]["realitySettings"] = {
            "show": False,
            "fingerprint": fp or "chrome",
            "serverName": sni or server,
            "publicKey": pbk,
            "shortId": sid,
            "spiderX": spx
        }
    elif security in ("tls", ""):
        tls_cfg = {
            "serverName": sni or host or server,
            "fingerprint": fp or "chrome"
        }
        if allow_insecure:
            tls_cfg["allowInsecure"] = True
        if alpn_raw:
            tls_cfg["alpn"] = [a.strip() for a in alpn_raw.split(",") if a.strip()]
        outbound["streamSettings"]["security"] = "tls"
        outbound["streamSettings"]["tlsSettings"] = tls_cfg

    if net_type == "ws":
        clean_path = re.sub(r"\?ed=\d+.*", "", raw_path) or "/"
        ws_settings = {"path": clean_path}
        if host or sni:
            ws_settings["headers"] = {"Host": host or sni}
        outbound["streamSettings"]["wsSettings"] = ws_settings
    elif net_type == "grpc":
        outbound["streamSettings"]["grpcSettings"] = {
            "serviceName": service_name,
            "multiMode": False
        }

    return outbound

def _parse_vmess(url, physical_ip=None):
    raw_b64 = url[8:]
    decoded = decode_base64_flexible(raw_b64)
    data = json.loads(decoded)

    server = data.get("add")
    port = int(data.get("port", 443))
    uuid = data.get("id")
    net = data.get("net", "tcp").lower()
    host = data.get("host", "")
    path = data.get("path", "/")
    tls = data.get("tls", "").lower()
    sni = data.get("sni", host or server)
    allow_insecure = data.get("insecure", False) in (True, 1, "1", "true")

    outbound = {
        "tag": "proxy",
        "protocol": "vmess",
        "settings": {
            "vnext": [{
                "address": server,
                "port": port,
                "users": [{
                    "id": uuid,
                    "alterId": int(data.get("aid", 0)),
                    "security": "auto"
                }]
            }]
        },
        "streamSettings": {
            "network": net
        }
    }
    if physical_ip:
        outbound["sendThrough"] = physical_ip

    if tls in ("tls", "1", "true"):
        tls_cfg = {
            "serverName": sni or host or server
        }
        if allow_insecure:
            tls_cfg["allowInsecure"] = True
        outbound["streamSettings"]["security"] = "tls"
        outbound["streamSettings"]["tlsSettings"] = tls_cfg

    if net == "ws":
        ws_settings = {"path": path}
        if host:
            ws_settings["headers"] = {"Host": host}
        outbound["streamSettings"]["wsSettings"] = ws_settings
    elif net == "grpc":
        outbound["streamSettings"]["grpcSettings"] = {
            "serviceName": path,
            "multiMode": False
        }

    return outbound

def _parse_shadowsocks(url, physical_ip=None):
    raw = url[5:]
    if "#" in raw:
        raw, _ = raw.split("#", 1)
    raw = raw.split("?", 1)[0]
    if "@" in raw:
        userinfo_b64, server_part = raw.split("@", 1)
        userinfo = decode_base64_flexible(userinfo_b64)
        if ":" in userinfo:
            method, password = userinfo.split(":", 1)
        else:
            method, password = userinfo, ""
        server, port_int = _split_host_port(server_part)
    else:
        decoded = decode_base64_flexible(raw)
        userinfo, server_part = decoded.split("@", 1)
        method, password = userinfo.split(":", 1)
        server, port_int = _split_host_port(server_part)

    outbound = {
        "tag": "proxy",
        "protocol": "shadowsocks",
        "settings": {
            "servers": [{
                "address": server,
                "port": port_int,
                "method": method,
                "password": password,
                "uot": True
            }]
        }
    }
    if physical_ip:
        outbound["sendThrough"] = physical_ip
    return outbound
