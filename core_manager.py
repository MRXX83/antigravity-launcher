"""
Antigravity Core Manager - Unified Backward-Compatible Facade
Exposes all modularized subsystem APIs across `modules/` for 100% backward
compatibility with existing scripts, test runners, and external callers.
"""

from modules.constants import (
    BASE_DIR,
    BUNDLE_DIR,
    DATA_DIR,
    SCRIPT_DIR,
    CONFIG_FILE,
    RUNNING_XRAY_CONFIG,
    RUNNING_SINGBOX_CONFIG,
    PID_FILE,
    LOG_FILE,
    TUN_LOG_FILE,
    WEBVIEW_CACHE_DIR,
    DEFAULT_PROXY_PORT,
    DEFAULT_SOCKS_PORT,
    DEFAULT_PROXY_HOST,
    DEFAULT_PROXY_SERVER,
    DEFAULT_BYPASS_LIST,
    HTML_FILE,
    ICON_FILE,
    XRAY_EXE,
    SINGBOX_EXE,
    ANTIGRAVITY_EXE,
    DEV_PROCESSES,
    DIRECT_DOMAINS,
    TUN_INTERFACE_NAME,
    TUN_IPV4_ADDRESS,
    DETACHED_FLAGS,
)

from modules.config_parser import (
    clean_config_url,
    extract_remark,
    extract_all_links,
    parse_link_to_outbound,
)

from modules.config_store import (
    load_settings,
    save_settings,
    get_active_config,
    add_config,
    delete_config,
    import_bulk_configs,
    get_default_configs,
)

from modules.system_proxy import (
    set_system_proxy,
    get_system_proxy_state,
    cleanup_system_proxy,
    disable_system_proxy,
    get_system_proxy_details,
)

from modules.network_tester import (
    is_port_in_use,
    test_connection,
    test_oauth_token,
    test_connection_full,
)

from modules.app_detector import (
    find_default_antigravity,
    prompt_browse_antigravity,
)

from modules.process_daemon import (
    spawn_detached_process,
    is_pid_alive,
    terminate_pid,
    terminate_processes_by_port,
    can_bind_port,
)

from modules.app_launcher import (
    launch_antigravity,
)

from modules.net_routing import (
    is_vpn_active,
    get_physical_ip,
)

from modules.proxy_config_gen import (
    build_xray_config,
    build_singbox_config,
    generate_xray_config,
    generate_singbox_tun_config,
)

from modules.proxy_daemon import (
    start_proxy,
    stop_proxy,
    is_proxy_running,
    is_core_running,
    get_xray_path,
    get_singbox_path,
)

# Optional UI re-exports for scripts that invoke UI components
try:
    from modules.ui_bridge import GatewayBridge, get_clipboard_text, read_clipboard_win32, pick_file_win32
except ImportError:
    GatewayBridge = None
    get_clipboard_text = None
    read_clipboard_win32 = None
    pick_file_win32 = None

try:
    from modules.ui_lifecycle import configure_webview2_environment, run_window
except ImportError:
    configure_webview2_environment = None
    run_window = None

# Backward-compatibility aliases
parse_link_to_xray_outbound = parse_link_to_outbound

__all__ = [
    # Constants & Paths
    "BASE_DIR",
    "BUNDLE_DIR",
    "DATA_DIR",
    "SCRIPT_DIR",
    "CONFIG_FILE",
    "RUNNING_XRAY_CONFIG",
    "RUNNING_SINGBOX_CONFIG",
    "PID_FILE",
    "LOG_FILE",
    "TUN_LOG_FILE",
    "WEBVIEW_CACHE_DIR",
    "HTML_FILE",
    "ICON_FILE",
    "DEFAULT_PROXY_PORT",
    "DEFAULT_SOCKS_PORT",
    "DEFAULT_PROXY_HOST",
    "DEFAULT_PROXY_SERVER",
    "DEFAULT_BYPASS_LIST",
    "XRAY_EXE",
    "SINGBOX_EXE",
    "ANTIGRAVITY_EXE",
    "DEV_PROCESSES",
    "DIRECT_DOMAINS",
    "TUN_INTERFACE_NAME",
    "TUN_IPV4_ADDRESS",
    "DETACHED_FLAGS",
    # Config parser
    "clean_config_url",
    "extract_remark",
    "extract_all_links",
    "parse_link_to_outbound",
    "parse_link_to_xray_outbound",
    # Config store
    "load_settings",
    "save_settings",
    "get_active_config",
    "add_config",
    "delete_config",
    "import_bulk_configs",
    "get_default_configs",
    # System proxy
    "set_system_proxy",
    "get_system_proxy_state",
    "cleanup_system_proxy",
    "disable_system_proxy",
    "get_system_proxy_details",
    # Network tester
    "is_port_in_use",
    "test_connection",
    "test_oauth_token",
    "test_connection_full",
    # App detector
    "find_default_antigravity",
    "prompt_browse_antigravity",
    # Process daemon
    "spawn_detached_process",
    "is_pid_alive",
    "terminate_pid",
    "terminate_processes_by_port",
    "can_bind_port",
    # App launcher
    "launch_antigravity",
    # Network routing
    "is_vpn_active",
    "get_physical_ip",
    # Proxy config generation
    "build_xray_config",
    "build_singbox_config",
    "generate_xray_config",
    "generate_singbox_tun_config",
    # Proxy daemon
    "start_proxy",
    "stop_proxy",
    "is_proxy_running",
    "is_core_running",
    "get_xray_path",
    "get_singbox_path",
    # UI Bridge & Lifecycle
    "GatewayBridge",
    "get_clipboard_text",
    "read_clipboard_win32",
    "pick_file_win32",
    "configure_webview2_environment",
    "run_window",
]
