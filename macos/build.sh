#!/bin/bash
# Build an ordinary user app. No admin rights or launch jobs.
set -euo pipefail
cd "$(dirname "$0")/.."
folder="$PWD"
app="${1:-$HOME/Applications/Viro.app}"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
python3 - "$folder" "$app" <<'PY'
from pathlib import Path
import plistlib,sys
p=Path(sys.argv[2])/'Contents/Info.plist'
p.write_bytes(plistlib.dumps(dict(CFBundleName='Viro', CFBundleExecutable='SihlRide',
  CFBundleIdentifier='local.sihlride.host', CFBundleShortVersionString='1.0',
  CFBundleVersion='1', CFBundlePackageType='APPL', LSUIElement=True, NSHighResolutionCapable=True,
  CFBundleIconFile='Viro', SihlFolder=sys.argv[1])))
PY
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/Viro.iconset"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" -s format png studio/mark.svg --out "$tmp/Viro.iconset/icon_${size}x${size}.png" >/dev/null
  twice=$((size*2))
  sips -z "$twice" "$twice" -s format png studio/mark.svg --out "$tmp/Viro.iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$tmp/Viro.iconset" -o "$app/Contents/Resources/Viro.icns"
xcrun swiftc -swift-version 5 -parse-as-library -O macos/Host.swift -o "$app/Contents/MacOS/SihlRide"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
echo "$app"
