#!/bin/sh
# Puts Prism Launcher's official x86_64 build (from its release AppImage, checked against prism.env) in DIR.
# Prism's own files aren't changed; only its self-updater is left out, since the package manager updates it.
# Usage: fetch-prism.sh DIR
set -eu
here=$(cd "$(dirname "$0")" && pwd)
. "$here/prism.env"
dest=$1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

curl -fsSL -o "$work/prism.AppImage" \
    "https://github.com/PrismLauncher/PrismLauncher/releases/download/$PRISM_VERSION/PrismLauncher-Linux-x86_64.AppImage"
echo "$PRISM_APPIMAGE_SHA256  $work/prism.AppImage" | sha256sum -c -
chmod +x "$work/prism.AppImage"
(cd "$work" && ./prism.AppImage --appimage-extract >/dev/null)

rm -f "$work/squashfs-root/bin/prismlauncher_updater" "$work/squashfs-root/bin/AppImageUpdate.AppImage"
rm -rf "$dest"
mkdir -p "$(dirname "$dest")"
mv "$work/squashfs-root" "$dest"
chmod -R u+rwX,go+rX,go-w "$dest"
QT_QPA_PLATFORM=offscreen HOME="$work" "$dest/bin/prismlauncher" --version 2>/dev/null | grep -q "$PRISM_VERSION" || {
    echo "Prism Launcher $PRISM_VERSION doesn't start from $dest" >&2
    exit 1
}
