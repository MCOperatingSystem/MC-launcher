#!/usr/bin/bash
# Builds the launcher's package for this system from this code: the MCOS Store's "Build from source"
# (see mcos-build.json). CurseForge stays off in a build made here (its key is a CI secret).
# Needs MCOS_SYSTEM (rpm, deb or pacman), MCOS_VERSION and MCOS_OUT.
set -euo pipefail
here=$(cd "$(dirname -- "$0")" && pwd)
version=${MCOS_VERSION:?} out=${MCOS_OUT:?}
mkdir -p "$out"
out=$(readlink -f "$out")
case ${MCOS_SYSTEM:?} in
    pacman)
        work=$(mktemp -d)
        trap 'rm -rf -- "$work"' EXIT
        cp -r "$here/." "$work/packaging"
        cp -r "$here/../src" "$here/../libexec" "$here/../data" "$work/"
        (cd "$work/packaging/arch" && MCOS_VERSION=$version makepkg --nodeps --noconfirm -f)
        cp "$work"/packaging/arch/*.pkg.tar.zst "$out/" ;;
    rpm | deb)
        "$here/build-packages.sh" "$version" "$out" "$MCOS_SYSTEM" ;;
    *) echo "unknown system: $MCOS_SYSTEM" >&2; exit 2 ;;
esac
ls -l "$out"
