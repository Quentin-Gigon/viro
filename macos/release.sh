#!/bin/bash
# Build the Mac app people download: dist/Viro-<version>-mac.dmg, for Apple silicon and Intel.
#
#   macos/release.sh 0.1.0
#
# With no Apple Developer account the app is signed ad hoc, and macOS asks each person to allow it
# once in System Settings. Set these to sign and notarize it so that it opens with a double-click:
#
#   VIRO_SIGN_IDENTITY   "Developer ID Application: Your Name (TEAMID)", from your login keychain
#   VIRO_NOTARY_PROFILE  a keychain profile made with `xcrun notarytool store-credentials`, or
#   VIRO_ASC_KEY, VIRO_ASC_KEY_ID, VIRO_ASC_ISSUER  an App Store Connect API key (path of the .p8)
#
# See docs/release.md.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Give the version, for example: macos/release.sh 0.1.0}"
if ! [[ "$version" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]]; then echo "Use a version like 0.1.0" >&2; exit 1; fi
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
bundle="${VIRO_BUNDLE_ID:-io.github.quentin-gigon.viro}"
build="${VIRO_BUILD:-$(git rev-list --count HEAD 2>/dev/null || echo 1)}"
identity="${VIRO_SIGN_IDENTITY:--}"
derived="$PWD/ios/.build/Release"
out="$PWD/dist"
dmg="$out/Viro-$version-mac.dmg"

python3 tools/landscapes.py  # They go into the app, too.

xcodebuild -quiet -project ios/SihlRide.xcodeproj -scheme SihlRide -configuration Release \
  -destination 'generic/platform=macOS,variant=Mac Catalyst' -derivedDataPath "$derived" \
  ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO CODE_SIGN_IDENTITY=- \
  PRODUCT_BUNDLE_IDENTIFIER="$bundle" PRODUCT_NAME=Viro MARKETING_VERSION="$version" \
  CURRENT_PROJECT_VERSION="$build" \
  COMPILER_INDEX_STORE_ENABLE=NO build

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
app="$stage/Viro.app"
ditto "$derived/Build/Products/Release-maccatalyst/Viro.app" "$app"
python3 - "$app/Contents/Info.plist" <<'PY'
import plistlib, sys
from pathlib import Path
info = Path(sys.argv[1])
values = plistlib.loads(info.read_bytes())
values['CFBundleName'] = values['CFBundleDisplayName'] = 'Viro'
values['NSBluetoothPeripheralUsageDescription'] = values['NSBluetoothAlwaysUsageDescription']
values.pop('SihlPersonalURL', None)  # A public build never carries anyone's server address.
info.write_bytes(plistlib.dumps(values))
PY
test -f "$app/Contents/Resources/studio/index.html"  # The rides inside the app.
archs="$(lipo -archs "$app/Contents/MacOS/Viro")"
[[ "$archs" == *arm64* && "$archs" == *x86_64* ]] || { echo "Expected a universal app, got: $archs" >&2; exit 1; }

sign=(codesign --force --options runtime --timestamp --sign "$identity")
if [[ "$identity" == "-" ]]; then sign=(codesign --force --sign -); fi
"${sign[@]}" --entitlements macos/Viro.entitlements "$app"
codesign --verify --deep --strict "$app"

mkdir -p "$out"
rm -f "$dmg"
ln -s /Applications "$stage/Applications"
hdiutil create -quiet -volname "Viro $version" -srcfolder "$stage" -fs HFS+ -format UDZO "$dmg"

if [[ "$identity" == "-" ]]; then
  echo "Ad hoc signed. macOS will ask each person to allow Viro once (docs/release.md)." >&2
else
  "${sign[@]}" "$dmg"
  if [[ -n "${VIRO_NOTARY_PROFILE:-}" ]]; then
    xcrun notarytool submit "$dmg" --keychain-profile "$VIRO_NOTARY_PROFILE" --wait
  elif [[ -n "${VIRO_ASC_KEY:-}" ]]; then
    xcrun notarytool submit "$dmg" --key "$VIRO_ASC_KEY" --key-id "$VIRO_ASC_KEY_ID" \
      --issuer "$VIRO_ASC_ISSUER" --wait
  else
    echo "Signed but not notarized: set VIRO_NOTARY_PROFILE or VIRO_ASC_KEY." >&2
    notarized=no
  fi
  if [[ "${notarized:-yes}" == yes ]]; then
    xcrun stapler staple "$dmg"
    spctl --assess --type open --context context:primary-signature "$dmg"
  fi
fi
(cd "$out" && shasum -a 256 "$(basename "$dmg")" > "$(basename "$dmg").sha256")
echo "$dmg"
