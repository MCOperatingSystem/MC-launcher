#!/bin/bash
# Lays out the launcher's files under DIR the way every package installs them:
#   /usr/bin/mcos-launcher                 start script
#   /usr/lib/mcos-launcher/mcos_launcher   the program
#   /usr/lib/mcos-launcher/{game-env,open-url}  helpers Prism runs
#   /usr/share/mcos-launcher               packs.json, pictures, CurseForge key (if CURSEFORGE_API_KEY is set)
# Usage: stage.sh DIR VERSION
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
root=$1 version=$2
lib=$root/usr/lib/mcos-launcher
share=$root/usr/share/mcos-launcher

install -Dm0755 "$repo/src/mcos-launcher" "$root/usr/bin/mcos-launcher"
mkdir -p "$lib" "$share"
(cd "$repo/src" && find mcos_launcher -name '*.py' -print0 | while IFS= read -r -d '' f; do
    install -Dm0644 "$f" "$lib/$f"
done)
sed -i "s|^__version__ = .*|__version__ = \"$version\"|" "$lib/mcos_launcher/__init__.py"
install -m0755 "$repo/libexec/game-env" "$repo/libexec/open-url" "$lib/"
install -m0644 "$repo/data/packs.json" "$repo/data/default-pack.png" "$repo/data/splash.png" \
    "$repo/data/mcos-launcher.png" "$share/"
if [ -n "${CURSEFORGE_API_KEY:-}" ]; then
    printf '%s' "$CURSEFORGE_API_KEY" > "$share/curseforge-api-key"
    chmod 0644 "$share/curseforge-api-key"
fi
install -Dm0644 "$repo/data/mcos-launcher.desktop" "$root/usr/share/applications/mcos-launcher.desktop"
install -Dm0644 "$repo/data/mcos-launcher.png" "$root/usr/share/pixmaps/mcos-launcher.png"
