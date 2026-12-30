#!/bin/bash
# Put Viro on your own iPhone or iPad from a Mac with Xcode. A free Apple Account is enough.
#
#   ios/install.sh                 # the one iPhone or iPad that is connected
#   ios/install.sh "Anna's iPad"   # a device by name, when several are connected
#
# Before you run it:
#   1. Sign in once in Xcode: Settings > Accounts > + > Apple Account.
#   2. Connect the device with a cable, unlock it and tap Trust.
#   3. On the device, turn on Settings > Privacy & Security > Developer Mode. It restarts.
#
#   VIRO_TEAM_ID     your team ID, when Xcode knows more than one team
#   VIRO_BUNDLE_ID   the app's ID on the device. Keep it the same to update the app in place.
#
# With a free account the app runs for 7 days. Run this again to renew it: rides stay on the
# device. A free account allows three such apps on a device. A paid Apple Developer account
# makes the app last a year, and TestFlight (ios/release.sh) removes the need for a Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
want="${1:-}"

team="${VIRO_TEAM_ID:-}"
if [[ -z "$team" ]]; then
  teams="$(defaults read com.apple.dt.Xcode IDEProvisioningTeamByIdentifier 2>/dev/null |
    sed -n 's/.*teamID = "\{0,1\}\([A-Z0-9]\{10\}\)"\{0,1\};.*/\1/p' | sort -u)"
  case "$(printf '%s\n' "$teams" | grep -c .)" in
    1) team="$teams" ;;
    0) echo "Xcode has no Apple Account yet. Add one in Xcode > Settings > Accounts." >&2; exit 1 ;;
    *) echo "Xcode knows several teams. Set VIRO_TEAM_ID to one of:" $teams >&2; exit 1 ;;
  esac
fi
# A free team keeps every app ID it registers, so the default differs from the one the published
# app uses: registering that one here would block it for the paid account later.
bundle="${VIRO_BUNDLE_ID:-viro.own.t$(printf '%s' "$team" | tr '[:upper:]' '[:lower:]')}"

work="$PWD/ios/.build/Device"
mkdir -p "$work"
unfinished() {
  echo "Xcode has not finished installing its components, so it cannot reach devices." >&2
  echo "Open Xcode once and let it install them, or run: sudo xcodebuild -runFirstLaunch" >&2
  exit 1
}
xcodebuild -checkFirstLaunchStatus >/dev/null 2>&1 || unfinished
# Device listing can hang when Xcode's device support is out of step, so give it a minute.
rm -f "$work/devices.json"
xcrun devicectl list devices --timeout 30 --json-output "$work/devices.json" >/dev/null 2>&1 &
listing=$!
for _ in $(seq 60); do kill -0 "$listing" 2>/dev/null || break; sleep 1; done
if kill -0 "$listing" 2>/dev/null; then kill "$listing" 2>/dev/null || true; fi
wait "$listing" 2>/dev/null || true
[[ -s "$work/devices.json" ]] || unfinished
device="$(xcrun python3 - "$work/devices.json" "$want" <<'PY'
import json, sys
wanted = sys.argv[2].strip().lower()
found = []
for device in json.load(open(sys.argv[1])).get("result", {}).get("devices", []):
    hardware = device.get("hardwareProperties", {})
    link = device.get("connectionProperties", {})
    name = device.get("deviceProperties", {}).get("name", "")
    if hardware.get("platform") != "iOS" or hardware.get("reality", "physical") != "physical":
        continue
    reachable = link.get("tunnelState") in ("connected", "disconnected") and link.get("pairingState") == "paired"
    ids = {name.lower(), str(device.get("identifier", "")).lower(), str(hardware.get("udid", "")).lower()}
    if wanted and wanted not in ids:
        continue
    found.append((reachable, hardware.get("udid", ""), name))
ready = [d for d in found if d[0]]
if len(ready) == 1:
    print(ready[0][1] + "\t" + ready[0][2])
elif not ready:
    known = ", ".join(d[2] for d in found) or "none"
    sys.exit("No iPhone or iPad is connected. Use a cable, unlock it and tap Trust. Known devices: " + known)
else:
    sys.exit("Several devices are connected. Name one: " + ", ".join('"' + d[2] + '"' for d in ready))
PY
)"
udid="${device%%$'\t'*}"
name="${device#*$'\t'}"

version="$(git describe --tags --abbrev=0 2>/dev/null | sed 's/^v//' || true)"
[[ "$version" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || version=0.1.0
build="$(git rev-list --count HEAD 2>/dev/null || echo 1)"

python3 tools/landscapes.py || echo "Some landscapes could not be fetched. Their courses use drawn scenery." >&2
echo "Building Viro $version ($build) for ${name}…"
if ! xcodebuild build -quiet -project ios/SihlRide.xcodeproj -scheme SihlRide -configuration Release \
    -destination "id=$udid" -derivedDataPath "$work/DerivedData" \
    -allowProvisioningUpdates -allowProvisioningDeviceRegistration \
    CODE_SIGN_STYLE=Automatic DEVELOPMENT_TEAM="$team" PRODUCT_BUNDLE_IDENTIFIER="$bundle" \
    PRODUCT_NAME=Viro MARKETING_VERSION="$version" CURRENT_PROJECT_VERSION="$build" \
    COMPILER_INDEX_STORE_ENABLE=NO > "$work/build.log" 2>&1; then
  if grep -q 'needs to be unlocked' "$work/build.log"; then
    echo "$name is locked. Unlock it, keep it awake and run this again." >&2
  elif grep -q 'Developer Mode disabled' "$work/build.log"; then
    echo "Developer Mode is off on $name. Turn it on in Settings > Privacy & Security >" >&2
    echo "Developer Mode, let the device restart, confirm, then run this again." >&2
  else
    grep -E 'error:' "$work/build.log" | sort -u | head -20 >&2 || true
    echo "The build failed. The full log is $work/build.log" >&2
  fi
  exit 1
fi
app="$work/DerivedData/Build/Products/Release-iphoneos/Viro.app"

echo "Installing on ${name}…"
xcrun devicectl device install app --device "$udid" "$app" >/dev/null
until="$(security cms -D -i "$app/embedded.mobileprovision" 2>/dev/null |
  plutil -extract ExpirationDate raw -o - - 2>/dev/null || true)"
if [[ -n "$until" ]]; then
  until="$(date -j -r "$(date -j -u -f '%Y-%m-%dT%H:%M:%SZ' "$until" '+%s' 2>/dev/null)" '+%e %B %Y, %H:%M' 2>/dev/null |
    sed 's/^ *//' || true)"
fi
echo "Viro is on $name${until:+ and runs until $until}."
echo "The first time, the device asks you to trust the developer:"
echo "  Settings > General > VPN & Device Management > your Apple Account > Trust."
