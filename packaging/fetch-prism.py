"""Puts Prism Launcher's official build in prism/ for the Windows and Mac versions of the launcher
(fetch-prism.sh does it for Linux). Two things come next to its own files: Qt's "offscreen" part, of
the very Qt version Prism has, which keeps Prism out of sight, and on Windows Microsoft's C++
library, which not every PC has. Its self-updater is left out.

On a Mac, prism/ gets one .zip that the launcher unpacks the first time it needs it."""

import glob
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

here = os.path.dirname(os.path.abspath(__file__))
dest = os.path.join(os.path.dirname(here), "prism")
with open(os.path.join(here, "prism.env"), encoding="utf-8") as f:
    env = dict(line.strip().split("=", 1) for line in f if "=" in line and not line.startswith("#"))
version, mac = env["PRISM_VERSION"], sys.platform == "darwin"
arm = platform.machine().lower() in ("arm64", "aarch64")
if mac:
    name, sha = f"PrismLauncher-macOS-{version}.zip", env["PRISM_ZIP_SHA256_MAC"]
else:
    name = f"PrismLauncher-Windows-MSVC-{'arm64-' if arm else ''}Portable-{version}.zip"
    sha = env["PRISM_ZIP_SHA256_WINDOWS_" + ("ARM64" if arm else "X64")]

work = tempfile.mkdtemp()
archive = os.path.join(work, name)
urllib.request.urlretrieve(
    f"https://github.com/PrismLauncher/PrismLauncher/releases/download/{version}/{name}", archive)
with open(archive, "rb") as f:
    if hashlib.sha256(f.read()).hexdigest() != sha:
        sys.exit(f"{name} isn't the file prism.env names")
subprocess.run([sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "-q", "--no-deps", "-d", work,
                f"PyQt6-Qt6=={env['PRISM_QT']}"], check=True)
qt = os.path.join(work, "qt")
with zipfile.ZipFile(glob.glob(os.path.join(work, "*.whl"))[0]) as z:
    z.extractall(qt)
qt = os.path.join(qt, "PyQt6", "Qt6")

shutil.rmtree(dest, ignore_errors=True)
os.makedirs(dest)
if mac:
    subprocess.run(["ditto", "-x", "-k", archive, os.path.join(work, "app")], check=True)
    app = os.path.join(work, "app", "Prism Launcher.app")
    shutil.copy(os.path.join(qt, "plugins", "platforms", "libqoffscreen.dylib"),
                os.path.join(app, "Contents", "PlugIns", "platforms"))
    # changed, so its maker's signature no longer fits: signed for this computer only, like the launcher
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app], check=True)
    program = os.path.join(app, "Contents", "MacOS", "prismlauncher")
    subprocess.run(["ditto", "-c", "-k", "--keepParent", app, os.path.join(dest, "prism-mac.zip")], check=True)
else:
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)
    # portable.txt would keep accounts and packs in the program's folder, gone with the next update
    for extra in ("portable.txt", "prismlauncher_updater.exe"):
        os.remove(os.path.join(dest, extra))
    shutil.copy(os.path.join(qt, "plugins", "platforms", "qoffscreen.dll"), os.path.join(dest, "platforms"))
    for dll in glob.glob(os.path.join(qt, "bin", "*140*.dll")):
        shutil.copy(dll, dest)
    program = os.path.join(dest, "prismlauncher.exe")
out = subprocess.run([program, "--version"], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), capture_output=True,
                     text=True, timeout=120)
print(out.stdout, out.stderr)
if out.returncode:
    sys.exit(f"Prism Launcher {version} doesn't start ({out.returncode})")
shutil.rmtree(work, ignore_errors=True)
