#!/usr/bin/bash
# Builds the MC OS launcher's package for this system from this code: the MCOS Store's "Build from source"
# (see mcos-build.json). Same steps as .github/workflows/mcos.yml, without the CurseForge key (that's a CI
# secret, so CurseForge mods stay off in a build made here).
# Needs MCOS_SYSTEM (rpm, deb or pacman), MCOS_VERSION and MCOS_OUT.
set -euo pipefail
root=$(cd "$(dirname -- "$0")/../../.." && pwd)
version=${MCOS_VERSION:?} out=${MCOS_OUT:?}
mkdir -p "$out"
out=$(readlink -f "$out")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$root"

# Gradle runs on Java 17 or 21 (not newer); the build itself uses a Java 17 toolchain, which Gradle finds or
# downloads by itself. Distros now ship 21 (17 is gone from Debian 13 and newer Fedora), so prefer 17, then 21.
for jdk in /usr/lib/jvm/java-17-openjdk* /usr/lib/jvm/java-17* /usr/lib/jvm/temurin-17* \
    /usr/lib/jvm/java-21-openjdk* /usr/lib/jvm/java-21* /usr/lib/jvm/temurin-21*; do
    if [ -x "$jdk/bin/javac" ]; then
        export JAVA_HOME=$jdk
        break
    fi
done
if [ -z "${JAVA_HOME:-}" ]; then
    # no Java 17 or 21 from the distro (Fedora 45 only has 25, too new for this Gradle): use Eclipse Temurin 21
    jdk=${XDG_CACHE_HOME:-$HOME/.cache}/mcos-build/temurin-21
    if [ ! -x "$jdk/bin/javac" ]; then
        case $(uname -m) in
            x86_64) arch=x64 ;;
            aarch64) arch=aarch64 ;;
            *) echo "no Java 21 for $(uname -m)" >&2; exit 1 ;;
        esac
        rm -rf "$jdk" && mkdir -p "$jdk"
        curl -fsSL "https://api.adoptium.net/v3/binary/latest/21/ga/linux/$arch/jdk/hotspot/normal/eclipse" \
            | tar -xz -C "$jdk" --strip-components=1
    fi
    export JAVA_HOME=$jdk
fi

./gradlew --no-daemon build -x test
jar=$(ls build/libs/*.jar | grep -v -- '-plain\|-sources' | head -1)
cp "$jar" "$work/mcos-launcher.jar"

dir=packaging/linux/mcos
case ${MCOS_SYSTEM:?} in
    pacman)
        mkdir -p "$work/arch"
        cp "$dir/arch/PKGBUILD" "$work/mcos-launcher.jar" "$dir/mcos-launcher" "$dir/mcos-launcher.desktop" \
            "$dir/mcos-launcher.png" "$work/arch/"
        (cd "$work/arch" && MCOS_VERSION=$version makepkg --nodeps --noconfirm -f)
        cp "$work"/arch/*.pkg.tar.zst "$out/" ;;
    rpm | deb)
        "$dir/build-packages.sh" "$work/mcos-launcher.jar" "$version" "$out" "$MCOS_SYSTEM" ;;
    *) echo "unknown system: $MCOS_SYSTEM" >&2; exit 2 ;;
esac
ls -l "$out"
