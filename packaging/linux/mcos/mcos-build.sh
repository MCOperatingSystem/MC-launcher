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

# Gradle and the build want Java 17 or 21 (the toolchain in build.gradle is 17, which Gradle fetches by
# itself if it's missing). Use an installed one; a system that only has a newer JDK (Fedora 45: JDK 25,
# too new for this Gradle) gets Eclipse Temurin 21, downloaded once into the user's cache.
for jdk in /usr/lib/jvm/java-17-openjdk* /usr/lib/jvm/java-17* /usr/lib/jvm/temurin-17* \
           /usr/lib/jvm/java-21-openjdk* /usr/lib/jvm/java-21* /usr/lib/jvm/temurin-21*; do
    if [ -x "$jdk/bin/javac" ]; then
        export JAVA_HOME=$jdk
        break
    fi
done
if [ -z "${JAVA_HOME:-}" ]; then
    jdk=${XDG_CACHE_HOME:-$HOME/.cache}/mcos-build/temurin-21
    if [ ! -x "$jdk/bin/javac" ]; then
        arch=$(uname -m); [ "$arch" = x86_64 ] && arch=x64
        echo "No JDK 17 or 21 here: downloading Eclipse Temurin 21"
        rm -rf "$jdk" && mkdir -p "$jdk"
        curl -fL --retry 3 "https://api.adoptium.net/v3/binary/latest/21/ga/linux/$arch/jdk/hotspot/normal/eclipse" |
            tar -xz -C "$jdk" --strip-components=1
    fi
    export JAVA_HOME=$jdk
fi
export PATH=$JAVA_HOME/bin:$PATH
echo "Using JDK $JAVA_HOME"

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
