#!/bin/bash
set -euo pipefail
export LC_ALL=C

cache=${1:?Pass a cache directory.}
mkdir -p "$cache"
cache=$(cd "$cache" && pwd)

fetch() {
    local url=$1 file=$2 expected=$3
    if [[ -f "$file" && $(openssl dgst -sha256 "$file" | awk '{print $NF}') == "$expected" ]]; then
        return
    fi
    curl --fail --location --silent --show-error --retry 2 --output "$file.partial" "$url"
    local actual
    actual=$(openssl dgst -sha256 "$file.partial" | awk '{print $NF}')
    if [[ "$actual" != "$expected" ]]; then
        printf 'SHA-256 mismatch for %s\n' "$file" >&2
        return 1
    fi
    mv "$file.partial" "$file"
}

fetch 'https://codeload.github.com/liusihang/Veyra-LocalizationPlus/tar.gz/refs/tags/localizationplus-db-2026.12.06' \
    "$cache/upstream.tar.gz" aa96e6adc0b3eb9150f482863593af1d8fb2190d30d780e29e44368656dd5622
mkdir -p "$cache/upstream"
tar -xzf "$cache/upstream.tar.gz" -C "$cache/upstream" --strip-components=1 \
    '*/scripts/gamesub/python/gamesub' '*/scripts/gamesub/native/compat' '*/LICENSE'

python_release='https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201'
fetch "$python_release-x86_64-apple-darwin-install_only_stripped.tar.gz" \
    "$cache/python-x86_64.tar.gz" 67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607
fetch "$python_release-aarch64-apple-darwin-install_only_stripped.tar.gz" \
    "$cache/python-arm64.tar.gz" 36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65

for architecture in arm64 x86_64; do
    mkdir -p "$cache/runtime-$architecture" "$cache/wheels-$architecture"
    tar -xzf "$cache/python-$architecture.tar.gz" --strip-components=1 -C "$cache/runtime-$architecture"
done

python="$cache/runtime-$(uname -m)/bin/python3.12"
for architecture in arm64 x86_64; do
    "$python" -m pip --isolated --disable-pip-version-check download --no-cache-dir --no-deps \
        --only-binary=:all: --implementation cp --python-version 3.12 --abi cp312 \
        --platform "macosx_13_0_$architecture" --index-url https://pypi.org/simple \
        --dest "$cache/wheels-$architecture" numpy==2.2.6 scipy==1.15.3 \
        numba==0.61.2 llvmlite==0.44.0 zstandard==0.25.0
done

if [[ ${2:-} == '--radio-db' ]]; then
    fetch 'https://github.com/liusihang/GTAVI-Radio-ZH/releases/download/2026-12-03-r3/Radio_library_CHS.zip' \
        "$cache/Radio_library_CHS.zip" 9c6ea4fea8fc10370198754bbae51ec077f444fff3063096e4ddf8ffbcb599c0
fi
