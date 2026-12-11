#!/bin/sh
# Launch the local receiver prototype inside the official Apple Silicon emulator.
set -eu
# Finder may start Terminal with only Apple's system path.
PATH="${PATH:-/usr/bin:/bin:/usr/sbin:/sbin}:/opt/homebrew/bin:/usr/local/bin"
export PATH
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
app_name='M5CardputerZero Emulator.app'
asset='M5CardputerZero-Emulator-macOS-arm64.zip'
release='dev-20260604-143818-b3b5b12'
sha='777045b720724364a93b2d603f93fc114207a90a5a5383d2ce2d3adf2fd938c9'

if [ "$(uname -sm)" != 'Darwin arm64' ]; then
    echo 'This launcher requires Apple Silicon macOS.' >&2
    exit 1
fi
case "$#:${1:-}" in
    0:|2:--gallery|2:--capture|2:--check-keys) ;;
    *) echo 'Usage: Run.command [--capture|--gallery|--check-keys OUTPUT_DIRECTORY]' >&2; exit 2 ;;
esac

cache=${DS5_EMULATOR_CACHE:-"$HOME/Library/Caches/cardputerzero-ds5-ui"}
app=${DS5_EMULATOR_APP:-"$cache/$app_name"}
mkdir -p "$cache"
work=$(mktemp -d "$cache/session.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [ ! -x "$app/Contents/MacOS/cardputer-emu" ]; then
    if [ -n "${DS5_EMULATOR_APP:-}" ]; then
        echo 'DS5_EMULATOR_APP does not contain the emulator executable.' >&2
        exit 1
    fi
    curl --fail --location --retry 2 -o "$work/$asset" "https://github.com/CardputerZero/Emulator/releases/download/$release/$asset"
    printf '%s  %s\n' "$sha" "$work/$asset" | shasum -a 256 -c -
    ditto -x -k "$work/$asset" "$work/unpacked"
    # Another simultaneous launch can finish the same download first.
    if [ ! -x "$app/Contents/MacOS/cardputer-emu" ]; then
        /bin/mv -n "$work/unpacked/$app_name" "$cache/" || [ -x "$app/Contents/MacOS/cardputer-emu" ]
    fi
fi

DS5_NODE=${DS5_NODE:-$(command -v node || true)}
DS5_RENDERER="$base/renderer.cjs"
DS5_PROTOTYPE=$(cd "$base/.." && pwd)/dualsense-receiver.html
export DS5_NODE DS5_RENDERER DS5_PROTOTYPE
if ! command -v brew >/dev/null; then
    echo 'Homebrew is required to locate the SDL2 development headers.' >&2
    exit 1
fi
sdl_include=$(brew --prefix sdl2)/include
if [ ! -x "$DS5_NODE" ] || [ ! -r "$sdl_include/SDL2/SDL.h" ]; then
    echo 'Install Node.js and Homebrew sdl2 before starting the emulator.' >&2
    exit 1
fi
# Resolve SDL2 and LVGL against the official host executable when it loads the app.
clang++ -std=c++17 -O2 -Wall -Wextra -dynamiclib -undefined dynamic_lookup -I"$sdl_include" \
    "$base/display.cpp" -framework CoreFoundation -framework CoreGraphics -framework ImageIO -o "$work/live-preview.dylib"

# Public macOS controller haptics run in an isolated helper with a bounded output lifetime.
DS5_FEEDBACK="$work/feedback"
if clang -fobjc-arc -O2 -Wall -Wextra "$base/feedback.m" -framework Foundation -framework GameController -framework CoreHaptics -o "$DS5_FEEDBACK"; then
    export DS5_FEEDBACK
else
    unset DS5_FEEDBACK
    echo 'This SDK cannot build the native feedback adapter. Starting the display with browser feedback support.' >&2
fi

if [ "$#" -eq 2 ]; then
    mkdir -p "$2" "$work/captures"
    if [ "$1" = --check-keys ]; then export DS5_KEY_CHECK=1; fi
    if [ "$1" != --capture ]; then
        export DS5_GALLERY_DIR="$work/captures"
    fi
    DS5_CAPTURE_DIR="$work/captures"
    export DS5_CAPTURE_DIR SDL_RENDER_DRIVER=software
fi
"$app/Contents/MacOS/cardputer-emu" "$work/live-preview.dylib"
if [ "$#" -eq 2 ]; then
    expected="home selftest pages edge joycon pro models feedback gyro"
    if [ "$1" = --check-keys ]; then expected="keys-feedback-open-finish"; fi
    if [ "$1" = --gallery ]; then
        expected="home management diagnostics feedback drawer emulator"
        for model in ds5 edge joycon pro; do
            for view in 2d front oblique side back; do expected="$expected $model-$view"; done
        done
    fi
    for name in $expected; do
        if [ ! -s "$work/captures/$name.png" ]; then
            echo "The emulator exited before $name.png was ready." >&2
            exit 1
        fi
    done
    if [ "$1" = --gallery ]; then
        swift "$base/make-gallery.swift" "$work/captures"
        python3 "$base/make-menu.py" "$work/captures"
    fi
    mv "$work"/captures/*.png "$2/"
    echo "Saved simulator captures in $2"
fi
