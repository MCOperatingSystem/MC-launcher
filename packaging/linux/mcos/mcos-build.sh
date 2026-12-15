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

# Gradle and the build want Java 17 (the toolchain in build.gradle); use it even if the default Java is newer
for jdk in /usr/lib/jvm/java-17-openjdk* /usr/lib/jvm/java-17* /usr/lib/jvm/temurin-17*; do
    if [ -x "$jdk/bin/javac" ]; then
        export JAVA_HOME=$jdk
        break
    fi
done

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
