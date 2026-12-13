#!/bin/bash
# Local Mac Catalyst build. No Apple team, provisioning profile or signing slot is needed.
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
derived="${SIHL_BUILD:-$PWD/ios/.build/Mac}"
target="${SIHL_RIDER_APP:-$HOME/Applications/Viro Rider.app}"
config=""
if [[ "${1:-}" = "--personal" ]]; then
  config="${SIHL_HOME:-$HOME/Library/Application Support/SihlRide}/private.json"
  if [[ ! -r "$config" ]]; then echo 'Set up your private HTTPS server first.' >&2; exit 1; fi
fi
xcodebuild -quiet -project ios/SihlRide.xcodeproj -scheme SihlRide -configuration Release \
  -destination 'platform=macOS,variant=Mac Catalyst' -derivedDataPath "$derived" \
  ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGN_IDENTITY=- \
  PRODUCT_BUNDLE_IDENTIFIER=org.sihlride.rider COMPILER_INDEX_STORE_ENABLE=NO build
app="$derived/Build/Products/Release-maccatalyst/SihlRide.app"
mkdir -p "$(dirname "$target")"
if [[ -e "$target" ]] && [[ "$(plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist")" != org.sihlride.rider ]]; then
  echo "An unrelated app already occupies $target" >&2
  exit 1
fi
ditto "$app" "$target"
python3 - "$target/Contents/Info.plist" "$config" <<'PY'
import json, plistlib, re, sys
from pathlib import Path
info = Path(sys.argv[1])
values = plistlib.loads(info.read_bytes())
values['CFBundleDisplayName'] = 'Viro Rider'
values['CFBundleName'] = 'Viro Rider'
values['NSBluetoothPeripheralUsageDescription'] = values['NSBluetoothAlwaysUsageDescription']
values.pop('SihlPersonalURL', None)
if sys.argv[2]:
    host = json.loads(Path(sys.argv[2]).read_text())['domain']
    if not re.fullmatch(r'[a-z0-9.-]+\.ts\.net:[0-9]+', host):
        raise ValueError('Expected your personal Tailscale HTTPS address.')
    values['SihlPersonalURL'] = 'https://' + host + '/'
info.write_bytes(plistlib.dumps(values))
PY
codesign --force --sign - "$target"
codesign --verify --deep --strict "$target"
echo "$target"
