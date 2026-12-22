#!/usr/bin/env bash
# Build Enigma for the web (WebAssembly) with Emscripten.
#
# Usage:
#   ./web/build.sh
#
# If emcc is not already on PATH, Emscripten is installed into web/.emsdk.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EMSDK_DIR="${EMSDK_DIR:-$ROOT/web/.emsdk}"

if ! command -v emcc >/dev/null 2>&1; then
  if [ ! -f "$EMSDK_DIR/emsdk_env.sh" ]; then
    echo "Emscripten not found; cloning emsdk into $EMSDK_DIR ..."
    git clone --depth 1 https://github.com/emscripten-core/emsdk.git "$EMSDK_DIR"
    "$EMSDK_DIR/emsdk" install latest
    "$EMSDK_DIR/emsdk" activate latest
  fi
  # shellcheck disable=SC1091
  source "$EMSDK_DIR/emsdk_env.sh" >/dev/null
fi

exec python3 "$ROOT/web/build.py" "$@"
