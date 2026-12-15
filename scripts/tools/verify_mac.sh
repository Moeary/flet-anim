#!/usr/bin/env bash
# Run on a Mac from an ordinary Terminal with a graphical login. Set CUBISM_SDK to
# an official SDK folder or ZIP to build the Live2D bridge. An existing one is kept.
# Set OFFSCREEN=1 to skip every check that opens windows on the desktop.
set -euo pipefail
if [[ -n "${1:-}" ]]; then
    [[ -f "$1" ]] || { echo "Expected an existing local Live2D model JSON" >&2; exit 1; }
    export LIVE2D_MODEL="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
fi
cd "$(dirname "$0")/../.."
echo "Testing $(uname -m) / macOS $(sw_vers -productVersion)"
if ! command -v pixi >/dev/null; then
    echo "Install Pixi 0.86+ from https://pixi.prefix.dev and reopen Terminal." >&2
    exit 1
fi
if [[ "$(uname -m)" = "arm64" && "$(sw_vers -productVersion | cut -d. -f1)" -lt 26 ]]; then
    echo "The locked Apple Silicon environment targets macOS 26+. See docs/guide/platforms.md." >&2
    exit 1
fi
xcrun --find clang++ >/dev/null || { echo "Xcode Command Line Tools are required." >&2; exit 1; }
if ! pixi install --locked; then
    echo "Check pixi --version. Pixi 0.84.0 cannot parse subdir. Use 0.86.0 or newer and preserve pixi.lock." >&2
    exit 1
fi
pixi run --locked cmake --version
pixi run --locked native --jobs 3
if [[ -n "${CUBISM_SDK:-}" ]]; then
    pixi run --locked python -m flet_anim build-live2d --jobs 3
fi
pixi run --locked python scripts/tools/probe_backends.py
pixi run --locked validate --sample spine --render
pixi run --locked examples-zip
pixi run --locked python -m flet_anim actions --sample spine --format pairs
export REQUIRE_SPINE=1
pixi run --locked test
if [[ -n "${OFFSCREEN:-}" ]]; then
    echo "Offscreen checks completed. Desktop window checks were skipped."
    exit
fi
pixi run --locked desktop-test
pixi run --locked actions-test
pixi run --locked gallery-test
pixi run --locked pet-test
pixi run --locked pet-move-test
echo "Desktop checks completed. Use pixi run demo to open Studio."
