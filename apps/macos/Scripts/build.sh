#!/bin/bash
set -euo pipefail
export LC_ALL=C

root=$(cd "$(dirname "$0")/.." && pwd)
project=$(cd "$root/../.." && pwd)
cache=${1:?Pass the directory prepared by Scripts/fetch.sh.}
cache=$(cd "$cache" && pwd)
build="$root/.build"
dist="$project/dist"
host_runtime="$cache/runtime-$(uname -m)/bin/python3.12"
upstream="$cache/upstream"
mkdir -p "$build" "$dist/LocalData"
staged_app=$(mktemp -d "$build/package.XXXXXX")/ViceSub.app
resources="$staged_app/Contents/Resources"
mkdir -p "$staged_app/Contents/MacOS" "$resources/Worker" "$resources/Runtime"

cp "$root/Sources/Info.plist" "$staged_app/Contents/Info.plist"
cp -R "$root/Sources/Localization/"*.lproj "$resources/"
cp "$project/core/recognition/"*.py "$project/core/recognition/"*.json "$resources/Worker/"
mkdir -p "$resources/Web"
cp "$project/core/server/companion.py" "$resources/Web/"
cp -R "$project/apps/web/." "$resources/Web/"
cp -R "$upstream/scripts/gamesub/python/gamesub" "$resources/Worker/gamesub"
cp "$upstream/LICENSE" "$resources/Worker/GameSub-GPL-3.0.txt"
cp "$project/LICENSE" "$resources/ViceSub-GPL-3.0.txt"
for worker_patch in "$project/core/recognition/gamesub-patches/"*.patch; do
  patch -s -d "$resources/Worker" -p1 < "$worker_patch"
done

bash "$root/Scripts/build-native.sh"
cp "$build/ViceSub" "$staged_app/Contents/MacOS/ViceSub"

compat="$upstream/scripts/gamesub/native/compat"
xcrun clang++ -arch arm64 -arch x86_64 -mmacosx-version-min=13.0 -std=c++20 -O3 \
    -dynamiclib -fvisibility=hidden "$compat/compat.cpp" "$compat/npc_sqlite.cpp" "$compat/peak_loops.cpp" \
    -o "$resources/Worker/gamesub/libgamesub_compat.dylib"

for arch in arm64 x86_64; do
    runtime="$resources/Runtime/$arch"
    ditto "$cache/runtime-$arch" "$runtime"
    packages="$runtime/lib/python3.12/site-packages"
    "$host_runtime" -m pip --isolated --disable-pip-version-check install --no-cache-dir --no-index \
        --find-links "$cache/wheels-$arch" --target "$packages" --platform "macosx_13_0_$arch" \
        --implementation cp --python-version 3.12 --abi cp312 --only-binary=:all: --no-deps --no-compile --upgrade \
        numpy==2.2.6 scipy==1.15.3 numba==0.61.2 llvmlite==0.44.0 zstandard==0.25.0
done

"$host_runtime" "$root/Scripts/make_icon.py" "$project/assets/ViceSub.png" "$resources/ViceSub.icns"

PYTHONPATH="$resources/Worker" PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 \
    "$resources/Runtime/$(uname -m)/bin/python3.12" "$root/Scripts/make_example.py" "$resources/Example"
codesign --force --sign - "$staged_app"
codesign --verify --strict "$staged_app"

if [[ -d "$dist/ViceSub.app" ]]; then
    mv "$dist/ViceSub.app" "$(mktemp -d "$build/previous.XXXXXX")/ViceSub.app"
fi
mv "$staged_app" "$dist/ViceSub.app"

if [[ -f "$cache/Radio_library_CHS.zip" && ! -f "$dist/LocalData/Radio_library_CHS.sqlite" ]]; then
    unzip -p "$cache/Radio_library_CHS.zip" GameSub/Radio_library_CHS.sqlite > "$dist/LocalData/Radio_library_CHS.sqlite.partial"
    mv "$dist/LocalData/Radio_library_CHS.sqlite.partial" "$dist/LocalData/Radio_library_CHS.sqlite"
fi
printf '%s\n' "$dist/ViceSub.app"
