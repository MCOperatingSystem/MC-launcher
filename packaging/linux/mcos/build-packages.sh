#!/bin/bash
# Makes the MC OS launcher's Linux packages, each with Prism Launcher:
#   mcos-launcher-VERSION-1.x86_64.rpm   Fedora (and MC OS)          Prism inside
#   mcos-launcher_VERSION_amd64.deb      Debian, Ubuntu, Mint...     Prism inside
#   MCOS-Launcher-VERSION-x86_64.AppImage  any distro                Prism and Java inside
# The Arch package and the Flatpak are made in their own jobs of .github/workflows/mcos.yml.
# Usage: build-packages.sh LAUNCHER_JAR VERSION OUT_DIR [KINDS]   (needs rpmbuild, dpkg-deb, curl)
#   KINDS: which to make, from "rpm deb appimage" (default: all three)
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
jar=$(readlink -f "$1")
version=$2
mkdir -p "$3"
out=$(readlink -f "$3")
kinds=" ${4:-rpm deb appimage} "
want() { [[ "$kinds" == *" $1 "* ]]; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

"$src/fetch-prism.sh" "$work/prism"

# the start script with this package's paths filled in
start_script() { # METHOD JAR PRISM DEST
    sed -e "s|@METHOD@|$1|" -e "s|@JAR@|$2|" -e "s|@PRISM@|$3|" "$src/mcos-launcher" > "$4"
    chmod 0755 "$4"
}

# /usr layout shared by the .rpm and .deb
stage() { # DIR METHOD
    local root=$1
    install -Dm0644 "$jar" "$root/usr/share/mcos-launcher/mcos-launcher.jar"
    mkdir -p "$root/usr/bin" "$root/usr/lib/mcos-launcher"
    start_script "$2" /usr/share/mcos-launcher/mcos-launcher.jar \
        /usr/lib/mcos-launcher/prism/bin/prismlauncher "$root/usr/bin/mcos-launcher"
    cp -a "$work/prism" "$root/usr/lib/mcos-launcher/prism"
    install -Dm0644 "$src/mcos-launcher.desktop" "$root/usr/share/applications/mcos-launcher.desktop"
    install -Dm0644 "$src/mcos-launcher.png" "$root/usr/share/pixmaps/mcos-launcher.png"
}

# Fedora .rpm
if want rpm; then
    stage "$work/rpm-root" rpm
    rpmbuild -bb --quiet --define "_topdir $work/rpmbuild" --define "mcosversion $version" \
        --define "stage $work/rpm-root" "$src/mcos-launcher.spec"
    cp "$work"/rpmbuild/RPMS/*/*.rpm "$out/"
fi

# Debian .deb
if want deb; then
    stage "$work/deb-root" deb
    mkdir -p "$work/deb-root/DEBIAN"
    size=$(du -sk --exclude=DEBIAN "$work/deb-root" | cut -f1)
    sed -e "s|@VERSION@|$version|" -e "s|@SIZE@|$size|" "$src/deb/control.in" > "$work/deb-root/DEBIAN/control"
    dpkg-deb --root-owner-group -Zxz --build "$work/deb-root" "$out/mcos-launcher_${version}_amd64.deb" >/dev/null
fi

if ! want appimage; then
    ls -l "$out"
    exit 0
fi

# AppImage, with its own Java (Eclipse Temurin 21 JRE) so it needs nothing from the distro
app="$work/MCOS-Launcher.AppDir"
mkdir -p "$app/usr/bin"
start_script appimage "" "" "$app/usr/bin/mcos-launcher"
install -m0644 "$jar" "$app/mcos-launcher.jar"
cp -a "$work/prism" "$app/prism"
install -m0755 "$src/appimage/AppRun" "$app/AppRun"
install -m0644 "$src/mcos-launcher.desktop" "$app/mcos-launcher.desktop"
install -m0644 "$src/mcos-launcher.png" "$app/mcos-launcher.png"
ln -s mcos-launcher.png "$app/.DirIcon"

if [ -n "${MCOS_JRE_TARBALL:-}" ]; then   # a JRE .tar.gz you already have (for builds without the GitHub API)
    cp "$MCOS_JRE_TARBALL" "$work/jre.tar.gz"
else
    auth=()
    [ -n "${GH_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GH_TOKEN")
    jre_url=$(curl -fsSL "${auth[@]}" https://api.github.com/repos/adoptium/temurin21-binaries/releases/latest \
        | grep -oE '"browser_download_url": *"[^"]*OpenJDK21U-jre_x64_linux_hotspot_[^"]*\.tar\.gz"' \
        | grep -oE 'https://[^"]+')
    curl -fsSL -o "$work/jre.tar.gz" "$jre_url"
    echo "$(curl -fsSL "$jre_url.sha256.txt" | cut -d' ' -f1)  $work/jre.tar.gz" | sha256sum -c -
fi
mkdir -p "$app/jre"
tar -xzf "$work/jre.tar.gz" -C "$app/jre" --strip-components=1

curl -fsSL -o "$work/appimagetool" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x "$work/appimagetool"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$work/appimagetool" --no-appstream "$app" \
    "$out/MCOS-Launcher-$version-x86_64.AppImage" >/dev/null

ls -l "$out"
