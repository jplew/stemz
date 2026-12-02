#!/bin/bash
# Build Channelz.app from the SwiftPM package.
#   scripts/build_app.sh            -> build/Channelz.app (release)
#   scripts/build_app.sh debug      -> debug configuration
# The development bundle points at this checkout's engine (engine/.venv). Bundling a relocatable
# Python runtime, signing and notarization are Phase 4 (see docs/decisions/0001).
set -euo pipefail

CONFIG="${1:-release}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/build/Channelz.app"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/engine/pyproject.toml")"

echo "Building Swift package ($CONFIG)…"
swift build --package-path "$ROOT/app" -c "$CONFIG" --product Channelz
BIN="$(swift build --package-path "$ROOT/app" -c "$CONFIG" --show-bin-path)/Channelz"

ENGINE="$ROOT/engine/.venv/bin/channelz-engine"
if [ ! -x "$ENGINE" ]; then
  echo "Engine environment missing; creating it (uv sync --extra demucs)…"
  (cd "$ROOT/engine" && uv sync --extra demucs)
fi

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Channelz"
printf '%s\n' "$ENGINE" > "$APP/Contents/Resources/engine-path.txt"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Channelz</string>
  <key>CFBundleDisplayName</key><string>Channelz</string>
  <key>CFBundleIdentifier</key><string>com.jplew.channelz</string>
  <key>CFBundleVersion</key><string>${VERSION}</string>
  <key>CFBundleShortVersionString</key><string>${VERSION}</string>
  <key>CFBundleExecutable</key><string>Channelz</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
</dict>
</plist>
PLIST

# Ad-hoc signature so Gatekeeper/TCC treat the bundle consistently during development.
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "Built $APP (engine: $ENGINE)"
