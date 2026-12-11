#!/usr/bin/env python3
"""Build APK for Farm Tree Manager targeting Android 15 (API 35)

This script builds the APK using the proper flet CLI invocation method.
"""

import subprocess
import sys
import os
import shutil
import time
from pathlib import Path

# Force UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Kill any stale Java/Gradle processes from previous builds
print("\nCleaning stale processes from previous builds...")
try:
    subprocess.run(["taskkill", "/f", "/im", "java.exe"], capture_output=True, timeout=10)
    print("  Killed java.exe processes")
except Exception:
    print("  No java.exe processes to kill")
try:
    subprocess.run(["taskkill", "/f", "/im", "dart.exe"], capture_output=True, timeout=10)
    print("  Killed dart.exe processes")
except Exception:
    print("  No dart.exe processes to kill")

PROJECT_ROOT = Path(__file__).resolve().parent

# Keystore path
KEYSTORE_PATH = PROJECT_ROOT / "keystore.jks"

# Read version from version.py
_version_file = PROJECT_ROOT / "version.py"
_ns = {}
exec(_version_file.read_text(), _ns)
APP_VERSION = _ns["version"]
BUILD_NUMBER = 69


def _keystore_setting(name: str, default: str = "") -> str:
    value = os.environ.get("FARMTREE_" + name.upper(), "").strip()
    if value:
        return value
    props_path = PROJECT_ROOT / "keystore.properties"
    if props_path.exists():
        for line in props_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            if key.strip() == name:
                return val.strip()
    return default


KEYSTORE_PASSWORD = _keystore_setting("storePassword")
KEYSTORE_KEY_PASSWORD = _keystore_setting("keyPassword") or KEYSTORE_PASSWORD
KEYSTORE_ALIAS = _keystore_setting("keyAlias", "farmtree")

if not KEYSTORE_PASSWORD:
    print("ERROR: keystore password is not configured.")
    print("Create keystore.properties next to this script (gitignored) with:")
    print("  storePassword=...")
    print("  keyPassword=...")
    print("  keyAlias=farmtree")
    print("or set FARMTREE_STOREPASSWORD / FARMTREE_KEYPASSWORD.")
    sys.exit(1)

FLET_BIN = shutil.which("flet")
if not FLET_BIN:
    _candidate = Path(sys.executable).with_name("flet.exe" if sys.platform == "win32" else "flet")
    if _candidate.exists():
        FLET_BIN = str(_candidate)
if not FLET_BIN:
    print("ERROR: flet CLI not found. Activate the project virtualenv first.")
    sys.exit(1)

# Correct JAVA_HOME for Gradle (JDK 17 required by AGP 8.x)
_JAVA_HOME = r"C:\Users\koul\java\17.0.13+11"
os.environ["JAVA_HOME"] = _JAVA_HOME
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"

print("=" * 70)
print("APK BUILD FOR ANDROID 15 (API 35) - FARM TREE MANAGER")
print("=" * 70)
print(f"Project: Farm Tree Manager v{APP_VERSION}")
print(f"Build Number: {BUILD_NUMBER}")
print(f"Target Android: API 35 (Android 15)")
print(f"Architecture: arm64-v8a")
print(f"JAVA_HOME: {_JAVA_HOME}")
print("=" * 70)

# Clean build artifacts
print("\nCleaning previous build artifacts...")
try:
    for dir_to_clean in ["build/flutter", "build/python-app", "build/site-packages", "build/web", "build/apk", "build/.hash"]:
        path = PROJECT_ROOT / dir_to_clean
        if path.exists():
            print(f"Removing {path}...")
            shutil.rmtree(path, ignore_errors=True)
    print("Clean completed")
except Exception as e:
    print(f"Note: Clean may have failed: {e}")

# Build command using the correct flet CLI invocation
build_cmd = [
    FLET_BIN,
    "build", "apk", ".",
    "--module-name", "main",
    "--org", "kouljihate",
    "--bundle-id", "kouljihate.farmtree",
    "--project", "FarmTree",
    "--product", "Farm Tree Manager",
    "--description", "Farm Tree Manager",
    "--android-signing-key-store", str(KEYSTORE_PATH),
    "--android-signing-key-store-password", KEYSTORE_PASSWORD,
    "--android-signing-key-password", KEYSTORE_KEY_PASSWORD,
    "--android-signing-key-alias", KEYSTORE_ALIAS,
    "--build-number", str(BUILD_NUMBER),
    "--build-version", APP_VERSION,
    "--arch", "arm64-v8a",
    "--split-per-abi",
    "--cleanup-app",
    "--no-rich-output",
    # Foreground camera, gallery reads and foreground location only: recording was
    # removed, so microphone and background location are not requested.
    "--permissions", "camera", "photo_library", "location",
    # ...but two of them still arrived in the merged manifest, so remove them here:
    #   * ACCESS_BACKGROUND_LOCATION - flet's "location" group adds it, the app only
    #     ever reads a foreground fix.
    #   * RECORD_AUDIO - added by the camera_android_camerax plugin manifest although
    #     captures are stills only (enable_audio=False).
    # Google Play reviews both, so they must not be requested.
    "--android-permissions",
    "android.permission.ACCESS_BACKGROUND_LOCATION=false",
    "android.permission.RECORD_AUDIO=false",
]

print(f"\nBuilding APK for Android 15...")
print(f"Timeout: 5400 seconds (90 minutes)")

print(f"\nStarting build process...")
print(f"This may take 15-60 minutes. Please wait...")

def _finalize_apk(project_root, app_version):
    apk_dir = project_root / "build" / "flutter" / "build" / "app" / "outputs" / "apk" / "release"
    versioned_name = f"FarmTree-v{app_version}-arm64-v8a.apk"
    print(f"\n" + "=" * 70)
    print("FINALIZING APK")
    print("=" * 70)
    # Gradle may keep building the APK after this script exits, so poll
    # for the produced APK and always rename it with the version number.
    deadline = time.time() + 40 * 60
    apk = None
    while time.time() < deadline:
        if apk_dir.exists():
            apks = list(apk_dir.glob("*.apk"))
            if apks:
                apk = max(apks, key=lambda f: f.stat().st_mtime)
                break
        time.sleep(15)
    if apk is None:
        print(f"\n" + "=" * 70)
        print("APK BUILD FAILED")
        print("=" * 70)
        print("No APK file was generated.")
        print(f"Looking in: {apk_dir}")
        print("=" * 70)
        return False
    target = project_root / "build" / "apk" / versioned_name
    if apk.name != versioned_name:
        if target.exists():
            target.unlink()
        apk.rename(target)
        apk = target
    print(f"\n" + "=" * 70)
    print("APK BUILD SUCCESSFUL")
    print("=" * 70)
    print(f"APK created: {apk}")
    print(f"APK size: {apk.stat().st_size / (1024 * 1024):.2f} MB")
    print(f"\n" + "=" * 70)
    print("APK TARGET SPECIFICATIONS - ANDROID 15 (API 35)")
    print("=" * 70)
    print(f"Target Android Version: API 35 (Android 15)")
    print(f"Architecture: ARM64-v8a (64-bit)")
    print(f"Application ID: kouljihate.farmtree")
    print(f"Version Code: {BUILD_NUMBER}")
    print(f"Version Name: {app_version}")
    print(f"Signing: farmtree keystore")
    print(f"Min SDK: 24")
    print(f"Target SDK: 36")
    print("=" * 70)
    print(f"\nAPK BUILD COMPLETED SUCCESSFULLY!")
    print(f"The APK is ready for distribution and installation.")
    return True


try:
    result = subprocess.run(
        build_cmd,
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=5400
    )
except subprocess.TimeoutExpired:
    result = None
    print("\n" + "=" * 70)
    print("BUILD TIMEOUT")
    print("=" * 70)
    print("flet exited by timeout, but Gradle may still be building the APK.")
    print("Waiting up to 40 minutes for the APK to be produced...")
except Exception as e:
    result = None
    print("\n" + "=" * 70)
    print("BUILD ERROR")
    print("=" * 70)
    print(f"Error during build: {e}")
    import traceback
    traceback.print_exc()
    print("=" * 70)

if result is not None:
    print("\n" + "=" * 70)
    print("BUILD OUTPUT")
    print("=" * 70)
    print(result.stdout.encode("utf-8", errors="replace").decode("utf-8"))

    if result.stderr:
        print("\n" + "=" * 70)
        print("BUILD ERRORS")
        print("=" * 70)
        print(result.stderr.encode("utf-8", errors="replace").decode("utf-8"))

    print(f"\nExit code: {result.returncode}")

ok = _finalize_apk(PROJECT_ROOT, APP_VERSION)
sys.exit(0 if ok else 1)
