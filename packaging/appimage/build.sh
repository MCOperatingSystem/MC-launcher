#!/bin/bash
# MC OS launcher AppImage: Python (python-appimage's manylinux build) with PyQt6 from PyPI, the launcher,
# Prism Launcher (official build) and Eclipse Temurin 21. Needs nothing from the distro except a desktop;
# Xvfb from the distro is used for the in-launcher sign-in when it's there.
# Usage: build.sh VERSION PRISM_DIR OUT_DIR   (GH_TOKEN helps with GitHub's API limits)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
version=$1 prism=$(readlink -f "$2") out=$(readlink -f "$3")
arch=$(uname -m)
case $arch in
    x86_64) java_arch=x64 ;;
    aarch64) java_arch=aarch64 ;;
    *) echo "no AppImage for $arch" >&2; exit 1 ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
auth=()
[ -n "${GH_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GH_TOKEN")

asset() { # REPO RELEASE_PATH REGEX
    curl -fsSL "${auth[@]}" "https://api.github.com/repos/$1/releases/$2" \
        | grep -oE '"browser_download_url": *"[^"]*"' | grep -oE 'https://[^"]+' | grep -E "$3" | head -1
}

py_url=$(asset niess/python-appimage tags/python3.12 "python3\.12\.[0-9]+-cp312-cp312-manylinux(2014|_2_28)_$arch\.AppImage\$")
curl -fsSL -o "$work/python.AppImage" "$py_url"
chmod +x "$work/python.AppImage"
(cd "$work" && ./python.AppImage --appimage-extract >/dev/null)
app=$work/squashfs-root
"$app/AppRun" -m pip install --quiet --no-cache-dir --no-warn-script-location PyQt6 PyQt6-WebEngine python-xlib

# python-appimage's own launcher keeps its environment set-up; ours goes in front of it
mv "$app/AppRun" "$app/AppRun.python"
rm -f "$app"/*.desktop "$app"/*.png "$app"/*.svg "$app/.DirIcon"
rm -rf "$app/usr/share/applications" "$app/usr/share/metainfo"
"$here/../stage.sh" "$app" "$version"
cp -a "$prism" "$app/usr/lib/mcos-launcher/prism"
install -m0755 "$here/AppRun" "$app/AppRun"
cp "$app/usr/share/applications/mcos-launcher.desktop" "$app/mcos-launcher.desktop"
cp "$app/usr/share/pixmaps/mcos-launcher.png" "$app/mcos-launcher.png"
ln -s mcos-launcher.png "$app/.DirIcon"

jre_url=$(asset adoptium/temurin21-binaries latest "OpenJDK21U-jre_${java_arch}_linux_hotspot_[^/]*\.tar\.gz\$")
curl -fsSL -o "$work/jre.tar.gz" "$jre_url"
echo "$(curl -fsSL "$jre_url.sha256.txt" | cut -d' ' -f1)  $work/jre.tar.gz" | sha256sum -c -
mkdir -p "$app/jre"
tar -xzf "$work/jre.tar.gz" -C "$app/jre" --strip-components=1

# check it starts before packing it up
QT_QPA_PLATFORM=offscreen "$app/AppRun" --version | grep -qF "$version"

# mktemp made some folders private; everyone who runs the AppImage must be able to read it
chmod -R a+rX "$app"

curl -fsSL -o "$work/appimagetool" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$arch.AppImage
chmod +x "$work/appimagetool"
ARCH=$arch APPIMAGE_EXTRACT_AND_RUN=1 "$work/appimagetool" --no-appstream "$app" \
    "$out/MCOS-Launcher-$version-$arch.AppImage" >/dev/null
