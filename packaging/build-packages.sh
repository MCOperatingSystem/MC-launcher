#!/bin/bash
# Makes the MC OS launcher's Linux packages:
#   mcos-launcher-VERSION-1.x86_64.rpm     Fedora (and MC OS)       Prism Launcher inside
#   mcos-launcher_VERSION_amd64.deb        Debian, Ubuntu, Mint...  Prism Launcher inside
#   MCOS-Launcher-VERSION-x86_64.AppImage  any distro               Python, Qt, Prism and Java inside
# The Arch package is made from packaging/arch/PKGBUILD (it uses Arch's own prismlauncher).
# Usage: build-packages.sh VERSION OUT_DIR [KINDS]   KINDS from "rpm deb appimage" (default: rpm deb)
# Needs rpmbuild / dpkg-deb / curl. Set CURSEFORGE_API_KEY to turn CurseForge on.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
version=$1
mkdir -p "$2"
out=$(readlink -f "$2")
kinds=" ${3:-rpm deb} "
want() { [[ "$kinds" == *" $1 "* ]]; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

"$here/fetch-prism.sh" "$work/prism"

stage() { # DIR
    "$here/stage.sh" "$1" "$version"
    cp -a "$work/prism" "$1/usr/lib/mcos-launcher/prism"
}

if want rpm; then
    stage "$work/rpm-root"
    rpmbuild -bb --quiet --define "_topdir $work/rpmbuild" --define "mcosversion $version" \
        --define "stage $work/rpm-root" "$here/mcos-launcher.spec"
    cp "$work"/rpmbuild/RPMS/*/*.rpm "$out/"
fi

if want deb; then
    stage "$work/deb-root"
    mkdir -p "$work/deb-root/DEBIAN"
    size=$(du -sk --exclude=DEBIAN "$work/deb-root" | cut -f1)
    sed -e "s|@VERSION@|$version|" -e "s|@SIZE@|$size|" "$here/debian/control.in" > "$work/deb-root/DEBIAN/control"
    dpkg-deb --root-owner-group -Zxz --build "$work/deb-root" "$out/mcos-launcher_${version}_amd64.deb" >/dev/null
fi

if want appimage; then
    "$here/appimage/build.sh" "$version" "$work/prism" "$out"
fi
ls -l "$out"
