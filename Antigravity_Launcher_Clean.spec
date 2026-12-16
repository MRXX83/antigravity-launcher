# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Spec: Antigravity Launcher Clean Portable Distribution
Optimized for zero-deadlock WebView2 lifecycle, complete module bundling,
and standalone portable execution without requiring local Python installation.
"""

import os
import sys

# Compute project root directory portably
LAUNCHER_DIR = os.path.abspath(SPECPATH) if 'SPECPATH' in globals() else os.path.dirname(os.path.abspath(__file__))

a = Analysis(
    [os.path.join(LAUNCHER_DIR, 'launcher.py')],
    pathex=[LAUNCHER_DIR],
    binaries=[
        # Core binaries and GeoIP/Geosite assets placed in 'core'
        (os.path.join(LAUNCHER_DIR, 'core', 'xray.exe'), 'core'),
        (os.path.join(LAUNCHER_DIR, 'core', 'geoip.dat'), 'core'),
        (os.path.join(LAUNCHER_DIR, 'core', 'geosite.dat'), 'core'),
        (os.path.join(LAUNCHER_DIR, 'core', 'wintun.dll'), 'core'),
        (os.path.join(LAUNCHER_DIR, 'core', 'nekobox_core.exe'), 'core'),
        # Root-level wintun.dll for components expecting it adjacent to launcher
        (os.path.join(LAUNCHER_DIR, 'wintun.dll'), '.'),
    ],
    datas=[
        (os.path.join(LAUNCHER_DIR, 'icon.ico'), '.'),
        (os.path.join(LAUNCHER_DIR, 'app_ui.html'), '.'),
    ],
    hiddenimports=[
        # Win32 & WebView2 runtime components
        'webview',
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
        'clr',
        'clr_loader',
        'pythonnet',
        'winreg',
        'ctypes',
        'ctypes.wintypes',

        # Process management and network libraries
        'psutil',
        'urllib.request',
        'urllib.parse',
        'urllib.error',

        # Unified Facade
        'core_manager',

        # Complete specialized subsystem modules
        'modules',
        'modules.constants',
        'modules.config_parser',
        'modules.config_store',
        'modules.system_proxy',
        'modules.network_tester',
        'modules.app_detector',
        'modules.process_daemon',
        'modules.proxy_daemon',
        'modules.proxy_core',
        'modules.proxy_config_gen',
        'modules.net_routing',
        'modules.app_launcher',
        'modules.ui_bridge',
        'modules.ui_lifecycle',
        'modules.ui_native',
        'tkinter',
        'tkinter.ttk',
        'tkinter.messagebox',
        'tkinter.filedialog',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Exclude large unused data science & machine learning libraries
        'numpy',
        'scipy',
        'pandas',
        'matplotlib',
        'torch',
        'cv2',
        'PIL',
        'pydantic',

        # Exclude test frameworks from distribution binary
        'unittest',
        'pytest',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Antigravity Launcher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # Windowed GUI application (no trailing console)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=False,  # Clean non-admin launch (no UAC prompt required for proxy/app launch)
    icon=[os.path.join(LAUNCHER_DIR, 'icon.ico')],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Antigravity Launcher',
)
