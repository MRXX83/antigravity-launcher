"""
Antigravity Launcher & Gateway - Bootstrap Entry Point
Decomposed and modularized for high stability and clean process lifecycle.
Modern Desktop Web UI (app_ui.html) is active by default.
"""

import sys
import os

# Ensure project root is in sys.path
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

from modules.ui_bridge import GatewayBridge
from modules.ui_lifecycle import run_window


def run_app():
    """
    Initializes GatewayBridge and starts the modern Desktop Web UI (app_ui.html).
    If --native is supplied, falls back to native Tkinter GUI.
    """
    if "--native" in sys.argv:
        from modules.ui_native import run_native_app
        run_native_app()
        return

    bridge = GatewayBridge()
    run_window(bridge)


if __name__ == "__main__":
    run_app()


