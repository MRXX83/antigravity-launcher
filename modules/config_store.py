"""
Config Store Sub-Module
Handles persistence, CRUD operations, atomic writes, and validation of settings in configs.json.
"""

import os
import sys
import json
import time
from .config_parser import extract_remark, parse_link_to_outbound, extract_all_links, clean_config_url

def get_base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    # 2 levels up from modules/
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BASE_DIR = get_base_dir()

def get_data_dir():
    try:
        test_file = os.path.join(BASE_DIR, ".write_test")
        with open(test_file, "w") as f:
            f.write("ok")
        os.remove(test_file)
        return BASE_DIR
    except Exception:
        pass
    appdata = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AntigravityLauncher")
    os.makedirs(appdata, exist_ok=True)
    return appdata

DATA_DIR = get_data_dir()
CONFIG_FILE = os.path.join(DATA_DIR, "configs.json")

def get_default_configs():
    return []

def load_settings():
    default_settings = {
        "active_config_id": "",
        "proxy_port": 10850,
        "enable_tun": False,
        "enable_system_proxy": True,
        "keep_open_launcher": True,
        "antigravity_path": "",
        "openbot_path": "",
        "core_path": "",
        "direct_rules": [],
        "configs": get_default_configs()
    }

    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Ensure defaults for missing keys
                for k, v in default_settings.items():
                    if k not in data:
                        data[k] = v
                if not data.get("active_config_id") and data.get("configs"):
                    data["active_config_id"] = data["configs"][0]["id"]
                return data
        except Exception:
            pass

    save_settings(default_settings)
    return default_settings

def save_settings(data):
    """Atomic write to prevent file corruption."""
    tmp_file = CONFIG_FILE + ".tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_file, CONFIG_FILE)
        return True
    except Exception as e:
        if os.path.exists(tmp_file):
            try:
                os.remove(tmp_file)
            except Exception:
                pass
        raise e

def get_active_config(settings=None):
    if settings is None:
        settings = load_settings()
    active_id = settings.get("active_config_id")
    configs = settings.get("configs", [])
    for c in configs:
        if c.get("id") == active_id:
            return c
    if configs:
        return configs[0]
    return None

def add_config(url, name=None, cid=None):
    """
    Validate and add a config. If name is omitted, it auto-extracts from #remark.
    Returns (success, config_dict or error_message).
    """
    url = clean_config_url(url)
    if not url:
        return False, "آدرس کانفیگ خالی یا نامعتبر است."

    try:
        parse_link_to_outbound(url)
    except Exception as e:
        return False, str(e)

    if not name or not name.strip():
        name = extract_remark(url)

    if not cid:
        cid = f"cfg_{int(time.time() * 1000)}"

    settings = load_settings()
    new_cfg = {
        "id": cid,
        "name": name.strip(),
        "url": url.strip()
    }

    # Check if duplicate URL exists, update name if so
    existing = next((c for c in settings.get("configs", []) if c.get("url") == new_cfg["url"]), None)
    if existing:
        existing["name"] = new_cfg["name"]
        settings["active_config_id"] = existing["id"]
        save_settings(settings)
        return True, existing

    settings.setdefault("configs", []).append(new_cfg)
    settings["active_config_id"] = cid
    save_settings(settings)
    return True, new_cfg

def delete_config(cid):
    """Delete a configuration and update active config if needed."""
    settings = load_settings()
    configs = settings.get("configs", [])
    if len(configs) <= 1:
        return False, "حداقل یک کانفیگ باید در لیست وجود داشته باشد."

    initial_len = len(configs)
    settings["configs"] = [c for c in configs if c.get("id") != cid]

    if len(settings["configs"]) == initial_len:
        return False, "کانفیگ مورد نظر یافت نشد."

    if settings.get("active_config_id") == cid:
        settings["active_config_id"] = settings["configs"][0]["id"] if settings["configs"] else ""

    save_settings(settings)
    return True, settings["active_config_id"]

def import_bulk_configs(raw_text):
    """Extract and add all valid configs found in raw text using a single atomic save. Returns (count, added_configs)."""
    links = extract_all_links(raw_text)
    if not links:
        return 0, []

    settings = load_settings()
    configs = settings.setdefault("configs", [])
    existing_by_url = {c.get("url"): c for c in configs if c.get("url")}

    added = []
    base_ts = int(time.time() * 1000)
    for idx, link in enumerate(links):
        url = clean_config_url(link)
        if not url:
            continue
        try:
            parse_link_to_outbound(url)
        except Exception:
            continue

        name = extract_remark(url).strip()
        if url in existing_by_url:
            existing = existing_by_url[url]
            existing["name"] = name
            settings["active_config_id"] = existing["id"]
            added.append(existing)
        else:
            cid = f"cfg_{base_ts}_{idx}"
            new_cfg = {"id": cid, "name": name, "url": url}
            configs.append(new_cfg)
            existing_by_url[url] = new_cfg
            settings["active_config_id"] = cid
            added.append(new_cfg)

    if added:
        save_settings(settings)
    return len(added), added


def parse_direct_rules(raw_input):
    """Parse newline/comma-separated direct IP/domain rules into a clean deduplicated list."""
    if isinstance(raw_input, list):
        tokens = [str(item) for item in raw_input]
    else:
        tokens = str(raw_input or "").replace("\r", "\n").replace(";", ",").replace("\n", ",").split(",")

    cleaned = []
    seen = set()
    for tok in tokens:
        item = tok.strip().strip('"').strip("'").strip()
        if not item:
            continue
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


def set_direct_rules(raw_input):
    """Save user direct IP/domain bypass rules atomically and return the normalized list."""
    rules = parse_direct_rules(raw_input)
    settings = load_settings()
    settings["direct_rules"] = rules
    save_settings(settings)
    return rules
