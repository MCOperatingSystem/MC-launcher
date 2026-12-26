# -*- mode: python -*-
# PyInstaller: the launcher for Windows (build.ps1) and Mac (MCOS-store/mac-kit), one folder.
import os
import sys

root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
src = os.path.join(root, "src")
sys.path.insert(0, src)
from PyInstaller.utils.hooks import collect_submodules

# Microsoft's sign-in page opens in the computer's own browser here, so no browser comes along
hidden = [m for m in collect_submodules("mcos_launcher") if not m.endswith("signin_page")]
datas = [(os.path.join(root, "data", f), "data") for f in os.listdir(os.path.join(root, "data"))
         if not f.endswith(".desktop")]
prism = os.path.join(root, "prism", "prism-mac.zip")  # (on Windows build.ps1 puts Prism in afterwards)
if os.path.exists(prism):
    datas.append((prism, "prism"))

a = Analysis([os.path.join(src, "mcos-launcher")], pathex=[src], hiddenimports=hidden, datas=datas,
             excludes=["tkinter", "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets"],
             runtime_hooks=[os.path.join(SPECPATH, "runtime.py")])
pyz = PYZ(a.pure)
utf8 = [("X utf8_mode=1", None, "OPTION")]  # files are UTF-8, like on Linux
icon = os.path.join(root, "data", "mcos-launcher.png")
gui = EXE(pyz, a.scripts, utf8, exclude_binaries=True, name="MCOS Launcher", console=False, icon=icon)
coll = COLLECT(gui, a.binaries, a.datas, name="MCOS Launcher")
