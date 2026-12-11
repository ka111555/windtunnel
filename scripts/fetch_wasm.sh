#!/usr/bin/env bash
# Vendor the Relate WebAssembly engine into web/vendor/relate-wasm/.
# The files are committed so GitHub Pages serves them directly; run this only
# to re-vendor or upgrade the engine version.
set -euo pipefail
VERSION="${1:-1.4.0}"
DEST="$(dirname "$0")/../web/vendor/relate-wasm"
mkdir -p "$DEST"
URL="https://github.com/relatedb/relate/releases/download/v${VERSION}/relate-relate-wasm-${VERSION}.tgz"
echo "fetching $URL"
curl -sSL "$URL" | tar xz --strip-components=1 -C "$DEST"
echo "vendored relate-wasm $VERSION into $DEST"
ls -la "$DEST"
