#!/usr/bin/env python3
"""
Antigravity Launcher - Automated Clean Distribution Packaging Script
Builds standalone binary via PyInstaller and packages complete distribution
into D:\\gemini\\antigravity-launcher-clean\\ and D:\\gemini\\antigravity-launcher-clean.zip.

Usage:
    python scripts/build_distribution.py [--clean] [--no-zip] [--target-dir <path>]
"""

import os
import sys
import shutil
import zipfile
import subprocess
import time
import argparse
from typing import List, Tuple

# Project root directory
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DEFAULT_DIST_DIR = r"D:\gemini\antigravity-launcher-clean"
DEFAULT_ZIP_PATH = r"D:\gemini\antigravity-launcher-clean.zip"
SPEC_FILE = os.path.join(PROJECT_ROOT, "Antigravity_Launcher_Clean.spec")


def log(msg: str, prefix: str = "[INFO]"):
    timestamp = time.strftime("%H:%M:%S")
    print(f"{timestamp} {prefix} {msg}")


def check_prerequisites() -> bool:
    """Verifies Python version, PyInstaller availability, and essential source assets."""
    log("Verifying build prerequisites...", prefix="[PREFLIGHT]")

    if sys.version_info < (3, 10):
        log(f"Python 3.10+ required. Current version: {sys.version}", prefix="[ERROR]")
        return False

    # Check PyInstaller command
    try:
        res = subprocess.run(
            ["pyinstaller", "--version"],
            capture_output=True,
            text=True,
            check=True
        )
        log(f"PyInstaller detected: v{res.stdout.strip()}")
    except Exception as e:
        log(f"PyInstaller not accessible: {e}. Please install via 'pip install pyinstaller'.", prefix="[ERROR]")
        return False

    # Check required core assets
    required_files = [
        os.path.join(PROJECT_ROOT, "launcher.py"),
        os.path.join(PROJECT_ROOT, "core_manager.py"),
        os.path.join(PROJECT_ROOT, "app_ui.html"),
        os.path.join(PROJECT_ROOT, "icon.ico"),
        os.path.join(PROJECT_ROOT, "wintun.dll"),
        os.path.join(PROJECT_ROOT, "core", "xray.exe"),
        os.path.join(PROJECT_ROOT, "core", "geoip.dat"),
        os.path.join(PROJECT_ROOT, "core", "geosite.dat"),
        os.path.join(PROJECT_ROOT, "core", "wintun.dll"),
        os.path.join(PROJECT_ROOT, "core", "nekobox_core.exe"),
        os.path.join(PROJECT_ROOT, "Antigravity_Launcher_Clean.spec"),
    ]

    for req in required_files:
        if not os.path.exists(req):
            log(f"Missing required build asset: {req}", prefix="[ERROR]")
            return False

    log("All prerequisites satisfied.", prefix="[PREFLIGHT]")
    return True


def clean_build_artifacts():
    """Removes previous build caches and PyInstaller staging folders."""
    log("Cleaning temporary build artifacts...", prefix="[CLEAN]")
    dirs_to_clean = [
        os.path.join(PROJECT_ROOT, "build", "Antigravity_Launcher_Clean"),
        os.path.join(PROJECT_ROOT, "dist", "Antigravity Launcher"),
    ]
    for d in dirs_to_clean:
        if os.path.exists(d):
            try:
                shutil.rmtree(d)
                log(f"Removed: {d}")
            except Exception as e:
                log(f"Could not remove {d}: {e}", prefix="[WARN]")


def run_pyinstaller_build() -> bool:
    """Executes PyInstaller using Antigravity_Launcher_Clean.spec."""
    log(f"Running PyInstaller build with {SPEC_FILE}...", prefix="[BUILD]")
    t0 = time.time()

    cmd = [
        "pyinstaller",
        "--noconfirm",
        "--clean",
        SPEC_FILE
    ]

    result = subprocess.run(cmd, cwd=PROJECT_ROOT)
    duration = time.time() - t0

    if result.returncode != 0:
        log(f"PyInstaller build failed with exit code {result.returncode}", prefix="[ERROR]")
        return False

    target_exe = os.path.join(PROJECT_ROOT, "dist", "Antigravity Launcher", "Antigravity Launcher.exe")
    if not os.path.exists(target_exe):
        log(f"Build output binary not found at: {target_exe}", prefix="[ERROR]")
        return False

    exe_size_mb = os.path.getsize(target_exe) / (1024 * 1024)
    log(f"PyInstaller build succeeded in {duration:.1f}s. Binary size: {exe_size_mb:.2f} MB", prefix="[SUCCESS]")
    return True


def robust_copy_tree(src: str, dst: str):
    """Recursively copies files from src to dst, gracefully handling files locked by background processes."""
    os.makedirs(dst, exist_ok=True)
    for root, dirs, files in os.walk(src):
        rel_path = os.path.relpath(root, src)
        target_dir = os.path.join(dst, rel_path)
        os.makedirs(target_dir, exist_ok=True)
        for f in files:
            s_file = os.path.join(root, f)
            d_file = os.path.join(target_dir, f)
            try:
                shutil.copy2(s_file, d_file)
            except Exception as e:
                if os.path.exists(d_file):
                    log(f"Locked existing file preserved: {f}", prefix="[WARN]")
                else:
                    log(f"Could not copy file: {f}: {e}", prefix="[WARN]")


def deploy_to_distribution_folder(dest_dir: str = DEFAULT_DIST_DIR, include_user_config: bool = True) -> bool:
    """
    Deploys compiled files, standalone core binaries, batch runner, and documentation
    to the target distribution directory (e.g. D:\\gemini\\antigravity-launcher-clean).
    Preserves existing user configurations (configs.json) if present.
    Completely purges target directory before deploying fresh artifacts.
    """
    log(f"Deploying distribution package to: {dest_dir}", prefix="[DEPLOY]")
    source_dist = os.path.join(PROJECT_ROOT, "dist", "Antigravity Launcher")

    if not os.path.exists(source_dist):
        log(f"Source distribution directory missing: {source_dist}", prefix="[ERROR]")
        return False

    os.makedirs(dest_dir, exist_ok=True)

    # 1. Preserve existing configs.json if present in destination
    saved_config = None
    dest_config_path = os.path.join(dest_dir, "configs.json")
    if os.path.exists(dest_config_path):
        try:
            with open(dest_config_path, "r", encoding="utf-8") as f:
                saved_config = f.read()
            log("Preserved existing user configs.json")
        except Exception as e:
            log(f"Could not read existing configs.json: {e}", prefix="[WARN]")

    # 2. Wipe the target folder to purge stale/contaminated files
    for item in os.listdir(dest_dir):
        item_path = os.path.join(dest_dir, item)
        try:
            if os.path.isdir(item_path):
                shutil.rmtree(item_path, ignore_errors=True)
            else:
                os.remove(item_path)
        except Exception as e:
            log(f"Could not delete {item_path}: {e}", prefix="[WARN]")

    # 3. Copy compiled binary & _internal directory
    for item in os.listdir(source_dist):
        s = os.path.join(source_dist, item)
        d = os.path.join(dest_dir, item)
        if os.path.isdir(s):
            robust_copy_tree(s, d)
        else:
            try:
                shutil.copy2(s, d)
            except Exception as e:
                if item.lower().endswith(".exe"):
                    log(f"Could not overwrite running executable {d}: {e}. Close Antigravity Launcher first.", prefix="[ERROR]")
                    return False
                log(f"Could not copy {s} to {d}: {e}", prefix="[WARN]")

    # 4. Ensure root-level core directory is populated for standalone script callers
    dest_core = os.path.join(dest_dir, "core")
    os.makedirs(dest_core, exist_ok=True)
    src_core = os.path.join(PROJECT_ROOT, "core")
    if os.path.exists(src_core):
        for item in os.listdir(src_core):
            src_file = os.path.join(src_core, item)
            dst_file = os.path.join(dest_core, item)
            if os.path.isfile(src_file):
                try:
                    shutil.copy2(src_file, dst_file)
                except Exception as e:
                    log(f"Could not copy core file {item}: {e}", prefix="[WARN]")

    # 5. Copy modules/ directory for standalone Python runner
    dest_modules = os.path.join(dest_dir, "modules")
    src_modules = os.path.join(PROJECT_ROOT, "modules")
    if os.path.exists(src_modules):
        robust_copy_tree(src_modules, dest_modules)

    # 6. Copy auxiliary runtime files and modular entry points
    aux_files = [
        ("launcher.py", "launcher.py"),
        ("core_manager.py", "core_manager.py"),
        ("wintun.dll", "wintun.dll"),
        ("icon.ico", "icon.ico"),
        ("app_ui.html", "app_ui.html"),
        ("run_launcher.bat", "run_launcher.bat"),
    ]

    for src_rel, dst_rel in aux_files:
        src_path = os.path.join(PROJECT_ROOT, src_rel)
        if os.path.exists(src_path):
            shutil.copy2(src_path, os.path.join(dest_dir, dst_rel))

    # 7. Restore or generate configs.json (local deploy only; never included in release zip)
    if include_user_config:
        if saved_config:
            with open(dest_config_path, "w", encoding="utf-8") as f:
                f.write(saved_config)
        elif os.path.exists(os.path.join(PROJECT_ROOT, "configs.json")):
            shutil.copy2(os.path.join(PROJECT_ROOT, "configs.json"), dest_config_path)

    # 8. Generate or update user README.txt
    readme_path = os.path.join(dest_dir, "README.txt")
    readme_content = """========================================================
     Antigravity Launcher - Portable Clean Package
========================================================

راهنمای استفاده سریع:
1. فایل Antigravity Launcher.exe را اجرا کنید.
   (بدون نیاز به نصب پایتون یا هیچ نرم‌افزار اضافی، آماده به کار)

2. با زدن دکمه Add Config کانفیگ‌های خود (vless://, trojan://, vmess://, ss://) را وارد کنید یا از کلیپ‌بورد بچسبانید.

3. دکمه '⚡ Test Ping' را بزنید تا وضعیت اتصال به گوگل و سرورهای هوش مصنوعی و Auth بررسی شود.

4. دکمه '🚀 Launch Antigravity' را بزنید تا برنامه با پروکسی اختصاصی و کامل باز شود.

نکات مهم:
- پس از بستن پنجره لانچر، فرایند پروکسی و Antigravity به کار خود در پس‌زمینه ادامه می‌دهند و هیچ توقف یا فریز رخ نمی‌دهد.
- تمام هسته‌های رسمی Xray و دیتافایل‌ها به صورت مستقل داخل پوشه core قرار دارند.
- احراز هویت هوش مصنوعی (Google OAuth Token) به صورت کامل بدون اختلال برقرار است.
- نیازی به حالت TUN نیست؛ ترافیک Antigravity به طور کامل و مستقیم ایزوله و پروکسی می‌شود.
========================================================
"""
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)

    log(f"Distribution deployed successfully to {dest_dir}", prefix="[SUCCESS]")
    return True


def create_distribution_zip(source_dir: str = DEFAULT_DIST_DIR, zip_path: str = DEFAULT_ZIP_PATH) -> bool:
    """Compresses the distribution directory into a zip archive with verified integrity."""
    log(f"Creating compressed distribution archive: {zip_path}...", prefix="[ARCHIVE]")
    t0 = time.time()

    # Exclude temporary cache folders, user configs, and runtime artifacts from archive
    excluded_names = {
        ".git", ".agents", "__pycache__", "webview_cache", ".write_test",
        "configs.json", "core_log.txt", "tun_log.txt", "proxy.pid", "tun.pid",
        "running_xray.json", "running_singbox.json",
    }

    os.makedirs(os.path.dirname(zip_path), exist_ok=True)
    tmp_zip = zip_path + ".tmp"

    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            base_folder = "antigravity-launcher-clean"
            for root, dirs, files in os.walk(source_dir):
                # Filter out excluded directory names in-place
                dirs[:] = [d for d in dirs if d not in excluded_names and not d.startswith(".")]

                for f in files:
                    if f in excluded_names or f.endswith((".tmp", ".log", ".pid")) or f.endswith("_log.txt"):
                        continue
                    full_path = os.path.join(root, f)
                    rel_path = os.path.relpath(full_path, source_dir)
                    archive_path = os.path.join(base_folder, rel_path).replace("\\", "/")
                    zf.write(full_path, archive_path)

        # Atomic replace
        if os.path.exists(zip_path):
            os.remove(zip_path)
        os.rename(tmp_zip, zip_path)

        # Integrity verification
        with zipfile.ZipFile(zip_path, "r") as zf:
            corrupt = zf.testzip()
            if corrupt:
                log(f"Archive verification failed! Corrupt file: {corrupt}", prefix="[ERROR]")
                return False

        duration = time.time() - t0
        zip_size_mb = os.path.getsize(zip_path) / (1024 * 1024)
        log(f"Archive created and verified in {duration:.1f}s. Size: {zip_size_mb:.2f} MB", prefix="[SUCCESS]")
        return True

    except Exception as e:
        log(f"Failed to create archive: {e}", prefix="[ERROR]")
        if os.path.exists(tmp_zip):
            try:
                os.remove(tmp_zip)
            except Exception:
                pass
        return False


def verify_distribution(dest_dir: str = DEFAULT_DIST_DIR, zip_path: str = DEFAULT_ZIP_PATH):
    """Prints a verified summary table of the generated distribution artifacts."""
    print("\n" + "=" * 70)
    print(" ANTIGRAVITY LAUNCHER - DISTRIBUTION PACKAGING SUMMARY")
    print("=" * 70)

    checks: List[Tuple[str, str, bool]] = [
        ("Launcher Executable", os.path.join(dest_dir, "Antigravity Launcher.exe"), True),
        ("WebView2 Internal Runtime", os.path.join(dest_dir, "_internal"), True),
        ("Bootstrap Launcher Script", os.path.join(dest_dir, "launcher.py"), True),
        ("Core Manager Facade", os.path.join(dest_dir, "core_manager.py"), True),
        ("Modules Subsystem", os.path.join(dest_dir, "modules"), True),
        ("Xray Core Binary", os.path.join(dest_dir, "core", "xray.exe"), True),
        ("Nekobox Sing-box Core", os.path.join(dest_dir, "core", "nekobox_core.exe"), True),
        ("GeoIP Database", os.path.join(dest_dir, "core", "geoip.dat"), True),
        ("Geosite Database", os.path.join(dest_dir, "core", "geosite.dat"), True),
        ("Wintun Adapter DLL", os.path.join(dest_dir, "wintun.dll"), True),
        ("Web UI File", os.path.join(dest_dir, "app_ui.html"), True),
        ("Application Icon", os.path.join(dest_dir, "icon.ico"), True),
        ("Batch Bootstrap Runner", os.path.join(dest_dir, "run_launcher.bat"), True),
        ("User Instructions (README)", os.path.join(dest_dir, "README.txt"), True),
        ("Distribution Zip Archive", zip_path, True),
    ]

    all_ok = True
    for label, path, required in checks:
        exists = os.path.exists(path)
        if exists:
            if os.path.isdir(path):
                file_count = sum(len(files) for _, _, files in os.walk(path))
                status = f"DIR ({file_count} files)"
            else:
                sz = os.path.getsize(path) / (1024 * 1024)
                status = f"FILE ({sz:.2f} MB)"
            print(f"  [OK]   {label:<30} : {status}")
        else:
            if required:
                all_ok = False
                print(f"  [FAIL] {label:<30} : MISSING ({path})")
            else:
                print(f"  [SKIP] {label:<30} : Optional not found")

    print("-" * 70)
    if all_ok:
        print("  RESULT: DISTRIBUTION READY FOR PRODUCTION DEPLOYMENT")
    else:
        print("  RESULT: ONE OR MORE REQUIRED ARTIFACTS ARE MISSING")
    print("=" * 70 + "\n")
    return all_ok


def main():
    parser = argparse.ArgumentParser(description="Build and package clean Antigravity Launcher distribution")
    parser.add_argument("--clean", action="store_true", default=True, help="Clean build directories before build")
    parser.add_argument("--no-zip", action="store_true", default=False, help="Skip creating .zip archive")
    parser.add_argument("--target-dir", default=DEFAULT_DIST_DIR, help="Target distribution directory")
    parser.add_argument("--zip-path", default=DEFAULT_ZIP_PATH, help="Target zip archive path")
    parser.add_argument("--no-user-config", action="store_true", default=False, help="Do not copy or restore configs.json into target directory")
    args = parser.parse_args()

    if not check_prerequisites():
        sys.exit(1)

    if args.clean:
        clean_build_artifacts()

    if not run_pyinstaller_build():
        sys.exit(1)

    if not deploy_to_distribution_folder(args.target_dir, include_user_config=not args.no_user_config):
        sys.exit(1)

    if not args.no_zip:
        if not create_distribution_zip(args.target_dir, args.zip_path):
            sys.exit(1)

    success = verify_distribution(args.target_dir, args.zip_path)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
