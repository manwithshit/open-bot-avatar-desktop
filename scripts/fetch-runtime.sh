#!/bin/bash
# Fetch + verify the pinned relocatable CPython runtime (python-build-standalone).
# Official release asset, fixed version, checksum verified against release SHA256SUMS.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p vendor/downloads
TAG=20251031
FILE=cpython-3.12.12+20251031-aarch64-apple-darwin-install_only_stripped.tar.gz
URL="https://github.com/astral-sh/python-build-standalone/releases/download/$TAG/cpython-3.12.12%2B20251031-aarch64-apple-darwin-install_only_stripped.tar.gz"
SHA=2539a9105e47237aa8caabeed20587778f4acf9c6c4b3fe77f9bc2fd320720d2
if [ ! -f "vendor/downloads/$FILE" ]; then
  curl -fsSL --retry 3 -o "vendor/downloads/$FILE" "$URL"
fi
echo "$SHA  vendor/downloads/$FILE" | shasum -a 256 -c -
if [ ! -f vendor/downloads/PBS-20251031-SHA256SUMS ]; then
  curl -fsSL --retry 3 -o vendor/downloads/PBS-20251031-SHA256SUMS \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$TAG/SHA256SUMS"
fi
grep -F "$FILE" vendor/downloads/PBS-20251031-SHA256SUMS