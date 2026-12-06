#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "$0")/../../.." && pwd)
archives=${1:?Pass the four-library ZIP download directory.}
runtime_app=${2:-$root/dist/ViceSub.app}
resources="$runtime_app/Contents/Resources"
runtime="$resources/Runtime/$(uname -m)/bin/python3.12"

exec "$runtime" -E -B -s "$resources/Worker/install_resources.py" \
    "$archives" "$root/dist/LocalData" --profile four
