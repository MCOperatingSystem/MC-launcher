# MC OS Launcher

The Minecraft launcher of MC OS. Fullscreen, made for playing rather than tinkering:

- **MC OS packs**: packs made for MC OS (PvP, building, technical, survival). They move to new Minecraft versions by themselves once all their mods are ready.
- **Modrinth modpacks**: search Modrinth and pick any modpack.
- **Custom pack**: pick a Minecraft version and a mod loader (Fabric, Quilt, Forge, NeoForge or none), then add mods.

Mods come from Modrinth, CurseForge and MC OS's own mods. When the game crashes, the launcher says why in plain words and fixes what it safely can. Mods update by themselves after a test run.

The game itself is started by an unmodified [Prism Launcher](https://prismlauncher.org), which stays hidden. Its Microsoft sign-in is shown inside the launcher's own window.

## Install

Every merge to `main` publishes a [release](https://github.com/MCOperatingSystem/MC-launcher/releases) with:

| File | For |
| --- | --- |
| `mcos-launcher-*.x86_64.rpm` | Fedora, MC OS |
| `mcos-launcher-*.aarch64.rpm` | Fedora, MC OS on an ARM computer |
| `mcos-launcher_*_amd64.deb` | Debian, Ubuntu, Mint |
| `mcos-launcher_*_arm64.deb` | Debian, Ubuntu on an ARM computer |
| `mcos-launcher-*.pkg.tar.zst` | Arch (needs `prismlauncher`) |
| `MCOS-Launcher-*-x86_64.AppImage` | any distro |
| `MCOS-Launcher-*-aarch64.AppImage` | any distro on an ARM computer |
| `mcos-launcher-*.apk` | Android 10 and later (updates come through the MCOS Updater) |
| `mcos-launcher-*-windows-setup.exe` | Windows 10 and 11 |
| `mcos-launcher-*-windows-arm64-setup.exe` | Windows 11 on an ARM computer (like a Snapdragon laptop) |
| `mcos-launcher-*-mac-apple-silicon-untested.dmg` | Mac, not tested |
| `mcos-launcher-*-mac-intel-untested.dmg` | Intel Mac, not tested |

**The Mac version is not tested:** nobody has tried it on a real Mac, so parts of it may not work. The first time, allow it in System Settings > Privacy & Security.

On Windows and Mac, signing in opens Prism Launcher and Microsoft's page in your browser, once. After that Prism stays hidden there too.

## On phones

`phone/` is the Android app: the same packs, mods and crash help with screens made for phones, on top of
[Amethyst](https://github.com/AngelAuraMC/Amethyst-Android) (LGPL-3.0), which runs Minecraft: Java Edition there.
`phone/android/prepare.py` puts them together. Try the screens on a computer with the MCOS Store's phone kit:
`python3 ../MCOS-store/phone-kit/dev.py phone`.

## Run from the code

Needs Python 3.10+, PyQt6 (with WebEngine), python-xlib, Xvfb and Prism Launcher.

```sh
python3 src/mcos-launcher --window
python3 -m unittest discover -s tests
```

`mcos-launcher --updater check|apply|sync-prism` is the Minecraft updater MC OS runs at login.

Packs from the old launcher (`~/.local/share/mcos-launcher/instances`) are carried over on first start.
