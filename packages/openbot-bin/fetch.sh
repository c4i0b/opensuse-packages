#!/usr/bin/env bash
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ver="$(awk '/^Version:/{print $2}' "$dir"/*.spec | head -1)"
base="https://github.com/nightly-labs/openbot/releases/download/v${ver}"
curl -fL "$base/OpenBot-${ver}-x86_64.AppImage" -o "$dir/OpenBot-${ver}-x86_64.AppImage"
curl -fL "https://raw.githubusercontent.com/nightly-labs/openbot/v${ver}/LICENSE" -o "$dir/LICENSE"
curl -fL "https://raw.githubusercontent.com/nightly-labs/openbot/v${ver}/build/icon.svg" -o "$dir/icon.svg"
echo "fetched openbot ${ver}"
