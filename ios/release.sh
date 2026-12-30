#!/bin/bash
# Send Viro to App Store Connect, where it becomes a TestFlight build and, later, an App Store
# release. One upload for iPhone and iPad, one for Mac. Needs a paid Apple Developer account.
#
#   ios/release.sh 0.1.0          # iPhone and iPad, then Mac
#   ios/release.sh 0.1.0 ios      # iPhone and iPad only
#   ios/release.sh 0.1.0 mac      # Mac only
#
#   VIRO_TEAM_ID      your ten-character Apple team ID
#   VIRO_ASC_KEY      path of an App Store Connect API key (.p8) with the App Manager role or higher
#   VIRO_ASC_KEY_ID   that key's ID
#   VIRO_ASC_ISSUER   the issuer ID shown above the keys in App Store Connect
#
# Xcode creates the certificates and profiles it needs through that key. See docs/release.md.
# This script has not run against a real account yet: read its output on the first upload.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Give the version, for example: ios/release.sh 0.1.0}"
what="${2:-all}"
if ! [[ "$version" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]]; then echo "Use a version like 0.1.0" >&2; exit 1; fi
case "$what" in ios|mac|all) ;; *) echo "Choose ios, mac or all" >&2; exit 1 ;; esac
for name in VIRO_TEAM_ID VIRO_ASC_KEY VIRO_ASC_KEY_ID VIRO_ASC_ISSUER; do
  if [[ -z "${!name:-}" ]]; then echo "Set $name first. See docs/release.md." >&2; exit 1; fi
done
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
bundle="${VIRO_BUNDLE_ID:-io.github.quentin-gigon.viro}"
build="${VIRO_BUILD:-$(git rev-list --count HEAD)}"
work="$PWD/ios/.build/Store"
key=(-allowProvisioningUpdates -authenticationKeyPath "$VIRO_ASC_KEY"
     -authenticationKeyID "$VIRO_ASC_KEY_ID" -authenticationKeyIssuerID "$VIRO_ASC_ISSUER")
mkdir -p "$work"
python3 tools/landscapes.py  # They go into the app, too.
cat > "$work/upload.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>upload</string>
  <key>teamID</key><string>$VIRO_TEAM_ID</string>
  <key>signingStyle</key><string>automatic</string>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
PLIST

send() {  # send <name> <destination> [extra build settings]
  local name="$1" destination="$2"; shift 2
  local archive="$work/Viro-$name.xcarchive"
  rm -rf "$archive"
  xcodebuild archive -quiet -project ios/SihlRide.xcodeproj -scheme SihlRide -configuration Release \
    -destination "$destination" -archivePath "$archive" "${key[@]}" \
    CODE_SIGN_STYLE=Automatic DEVELOPMENT_TEAM="$VIRO_TEAM_ID" PRODUCT_BUNDLE_IDENTIFIER="$bundle" \
    PRODUCT_NAME=Viro MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$build" \
    COMPILER_INDEX_STORE_ENABLE=NO "$@"
  xcodebuild -exportArchive -archivePath "$archive" -exportOptionsPlist "$work/upload.plist" \
    -exportPath "$work/$name" "${key[@]}"
  echo "Sent Viro $version ($build) for $name. It appears in TestFlight after Apple processes it."
}

if [[ "$what" != mac ]]; then send ios 'generic/platform=iOS'; fi
if [[ "$what" != ios ]]; then
  # The Mac build runs in the App Sandbox with the same rights as the download from GitHub.
  send mac 'generic/platform=macOS,variant=Mac Catalyst' ONLY_ACTIVE_ARCH=NO \
    CODE_SIGN_ENTITLEMENTS="$PWD/macos/Viro.entitlements"
fi
