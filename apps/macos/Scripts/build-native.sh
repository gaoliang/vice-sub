#!/bin/bash
set -euo pipefail
export LC_ALL=C

root=$(cd "$(dirname "$0")/.." && pwd)
build="$root/.build"
mkdir -p "$build"
swiftc=${VICESUB_SWIFTC:-$(xcrun --find swiftc)}
sdk=${VICESUB_MACOS_SDK:-$(xcrun --show-sdk-path)}
swift_root=$(cd "$(dirname "$swiftc")/.." && pwd -P)

# Some CLT upgrades leave the older declaration beside its replacement.
headers="$swift_root/include/swift"
if [[ -f "$headers/module.modulemap" && -f "$headers/bridging.modulemap" ]] \
    && grep -q '^module SwiftBridging' "$headers/module.modulemap" \
    && grep -q '^module SwiftBridging' "$headers/bridging.modulemap"; then
    fingerprint=$(openssl dgst -sha256 "$swiftc" | awk '{print substr($NF, 1, 12)}')
    cleaned="$build/CommandLineTools-$fingerprint"
    if [[ ! -x "$cleaned/usr/bin/swiftc" ]]; then
        staging=$(mktemp -d "$build/toolchain.XXXXXX")
        cp -cR "$swift_root" "$staging/usr"
        mv "$staging/usr/include/swift/module.modulemap" "$staging/legacy-SwiftBridging.modulemap"
        mv "$staging" "$cleaned"
    fi
    swift_root="$cleaned/usr"
    swiftc="$swift_root/bin/swiftc"
fi

module_cache=${VICESUB_SWIFT_CACHE:-$build/swift-cache}
mkdir -p "$module_cache"
for arch in arm64 x86_64; do
    xcrun clang -arch "$arch" -mmacosx-version-min=13.0 -isysroot "$sdk" -fobjc-arc -O2 \
        -c "$root/Sources/RadioStation.m" -o "$build/RadioStation-$arch.o"
    "$swiftc" -sdk "$sdk" -resource-dir "$swift_root/lib/swift" -module-cache-path "$module_cache" \
        -swift-version 5 -O -parse-as-library -target "$arch-apple-macosx13.0" \
        -import-objc-header "$root/Sources/RadioStation.h" "$root/Sources/CaptionView.swift" \
        "$root/Sources/ResourceDownloads.swift" "$root/Sources/WebCompanion.swift" \
        "$build/RadioStation-$arch.o" -framework AppKit -framework AVFoundation -framework UniformTypeIdentifiers \
        -o "$build/ViceSub-Swift-$arch"
done
xcrun lipo -create "$build/ViceSub-Swift-arm64" "$build/ViceSub-Swift-x86_64" -output "$build/ViceSub"
