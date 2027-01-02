# Viro for iPhone, iPad and Mac

This iOS 17+ and Mac Catalyst app shows Viro in WKWebView. CoreBluetooth connects directly to the trainer, sensors and optional handlebars. There are no third-party app dependencies, server addresses or signing credentials in the project.

The app rides on its own. It carries the web app (`studio/`) inside it and serves it at `viro://app/`, with no server. It uses the network only to ask the rider’s own AI, once they have connected one (`OwnAI.swift`, see [docs/ai-coach.md](../docs/ai-coach.md)). Rides are saved in the app’s own folder (`Application Support/Viro/rides`). A coach’s sessions and Send to Strava need a Viro server, so the app hides them. `PhoneRemote.swift` lets a phone on the same Wi-Fi be the remote: it listens only after the rider opens **Phone remote**, serves only the remote’s page, and wants the random key from the QR code for the list of workouts and courses, the live numbers and the buttons. The app can instead show your own Viro server: open the menu (Command-comma on a Mac, a two-finger double-tap on iPhone and iPad) and choose **Use my own server…**. **Ride on this device** goes back.

To get the Mac app without building it, see [Download the app](../README.md#download-the-app). [docs/release.md](../docs/release.md) covers how releases, TestFlight and the App Store work.

## Install on your own iPhone or iPad

Until Viro is on TestFlight, the only way onto an iPhone or iPad is from a Mac with Xcode. A free Apple Account is enough.

1. In Xcode, open **Settings → Accounts**, press **+** and sign in with your Apple Account. Xcode creates a free **Personal Team**.
2. Connect the iPhone or iPad to the Mac with a cable, unlock it and tap **Trust**.
3. On the device, open **Settings → Privacy & Security → Developer Mode**, turn it on and let the device restart.
4. From the project root, run:

   ```sh
   ios/install.sh                 # the one device that is connected
   ios/install.sh "Anna’s iPad"   # a device by name, when several are connected
   ```

5. The first time, the device refuses to open the app until you trust yourself as its developer: **Settings → General → VPN & Device Management →** your Apple Account **→ Trust**. The device needs an internet connection for this step.

Limits of a free Apple Account:

- **The app runs for 7 days.** After that it no longer opens. Run `ios/install.sh` again to renew it. Your rides stay on the device as long as you do not delete the app.
- A free account allows three such apps on one device and ten new app IDs a week.
- The script gives the app an ID of your own (`viro.own.t` plus your team ID). Set `VIRO_BUNDLE_ID` to choose another. Use the same ID every time, or the device treats the new build as a separate app with no rides.

With a paid Apple Developer account the installed app lasts a year, and TestFlight removes the need for a Mac altogether. See [docs/release.md](../docs/release.md).

## Mac

With Xcode installed, run `macos/build_rider.sh` from the project root and open `~/Applications/Viro Rider.app`. It rides on its own. With an existing private Tailscale configuration, `macos/build_rider.sh --personal` makes the app open your server instead. Keep personal builds private. The local Mac app uses ad hoc signing and does not require a development profile. Press Command-comma to reload, or to switch between the rides in the app and your own server. The separate bicycle menu-bar app runs the server.

## Run from source

1. Open `SihlRide.xcodeproj` in Xcode on a Mac. The shared scheme is **SihlRide**. The generated project is included. Run `xcodegen generate` from this directory only when regenerating from `project.yml`, before making local signing changes.
2. For your own device, select the SihlRide target, choose your team in **Signing & Capabilities** and replace `org.example.SihlRide` with a unique bundle identifier. Keep personal signing changes local.
3. Select your iPhone or iPad, enable Developer Mode if iOS asks, and use **Run** in Xcode. A generic unsigned verification build cannot be installed.
4. The app opens the rides inside it. To use your own Viro server instead, double-tap with two fingers and choose **Use my own server…**. Enter the final HTTPS address of your Viro site, with the path if applicable. The device must be able to reach the server and trust its TLS certificate. Use a bare host or host and path, with an optional port. Omit credentials, tokens, query strings and fragments. Tap **Trust and open ride** only for a server you control.
5. Open **Devices**, tap **Pair** for a trainer or sensor, check the origin and permissions, then tap **Scan for devices**. Allow Bluetooth when iOS asks. Select a matching row and tap **Pair**. Repeat for each accessory. Close competing apps and wake the trainer if it is missing.

The device remembers a server address locally. Double-tap the ride with two fingers to reload, change the address or go back to the rides in the app. You can also enable **Edit address on next open** in the app’s iOS Settings entry. Pause and save before either action.

The app supports portrait and landscape, including iPad split views. The ride and remote screens keep the display awake in the foreground, on a Mac too. Auto-lock returns on the home screen or when the app loses focus.

## Browser interface

`Ride/Bluetooth.js` loads at document start in the trusted main frame. Viro uses its ordinary Web Bluetooth path. The app provides the following subset.

- `navigator.bluetooth.requestDevice({ filters, optionalServices })` requires a user gesture. Filters are alternatives. Conditions in one filter must all match. Supported keys are `services`, `name`, `namePrefix` and a single `manufacturerData` company identifier. Use a service filter or include the service in `optionalServices` when selecting by name.
- `navigator.bluetooth.getDevices()` exists only in the rides inside the app. It returns the devices the rider paired there before, at most eight, and connects to none of them.
- The selected device exposes `id`, `name`, `gatt` and standard event listeners for `gattserverdisconnected`. IDs are random grants, not Bluetooth identifiers. On your own server’s pages they are scoped to the document. `gatt.connect()` resolves to the GATT server, `connected` tracks its state and `disconnect()` is synchronous.
- `server.getPrimaryService(uuid)` and `service.getCharacteristic(uuid)` accept numerical UUIDs, canonical strings and the standard names used by the ride.
- Characteristics implement `startNotifications()`, `stopNotifications()`, `readValue()`, `writeValueWithResponse(buffer)` and `writeValueWithoutResponse(buffer)`. Both reads and `event.target.value` in a `characteristicvaluechanged` event are DataViews. EventTarget supports adding and removing listeners. Writes respect typed-array and DataView offsets, characteristic properties and the negotiated size limit.

| Profile | Service | Native access |
| --- | --- | --- |
| Fitness Machine | `1826` | Read and subscribe, write to control point `2AD9` only |
| Cycling Power | `1818` | Read and subscribe |
| Heart Rate | `180D` | Read and subscribe |
| Cycling Speed and Cadence | `1816` | Read and subscribe |
| Battery and Device Information | `180F`, `180A` | Read and subscribe where supported |
| Ride and OpenBikeControl handlebars | `FC82` and the ride’s 128-bit service IDs | Notifications and the designated handshake or haptic characteristics |

## Trust, safety and limits

- With your own server, WebKit checks the HTTPS scheme, exact host and effective port. It blocks other origins, frames, popups, arbitrary downloads and certificate exceptions. The configured path is the starting page. The **entire origin** is trusted, so serve only your own content, including scripts, fonts and API endpoints, there.
- The rides inside the app load only from `viro://app/`, which the app itself answers from its bundle. The same rules block every other address, so these pages cannot reach the network. Only native code can choose `viro://app/`: the address field accepts HTTPS addresses only. A tapped web link (map credits) opens in the browser, and the licence texts open in a sheet.
- Only the selected device reaches the web page. Pair grants access to the requested services. On your own server’s pages the grant ends with the document. The rides inside the app keep it, so that you choose each device once. iOS handles any additional bonding required by the peripheral. Merely selecting the device does not issue a control command. A trusted page with an approved FTMS device can change resistance.
- Discovery expires after 45 seconds. The picker also times out if left unopened for scanning. GATT operations run in order per peripheral, with a 10-second timeout. A timeout disconnects that peripheral to discard late replies. Reconnect and rediscover its services before continuing.
- Going into the background disconnects accessories. If a ride is open, it pauses, and Viro reconnects the devices by itself when you come back. While something covers the app, such as Control Center or a call, the app passes nothing on in either direction. The ride pauses then too, and pedalling carries it on afterwards. Reloading or changing your own server’s page revokes its grants, and you pair again. The rides inside the app get their devices back after a reload or a restart, and connect only when the rider presses **Reconnect** or starts a ride. There is no unrestricted scanning, HealthKit integration or background recording. The site may retain its own per-origin settings and ride records in WebKit storage.
- **Pause or finish before locking the screen or switching apps.** A sudden Bluetooth disconnect cannot guarantee that the trainer releases its last resistance setting. Stop pedalling if control is lost.
- FIT, TCX and ZWO download links open the native share sheet. Use **Save to Files** or select another destination. The source must be a same-origin HTTPS URL without redirects or a local blob from the configured page. Filenames and file signatures are checked. The limit is 16 MiB per file. Temporary protected files are removed on completion, cancellation or the next launch after an interruption.
- Hardware features depend on the trainer, accessory firmware and iOS. Test pairing, cancellation, reconnecting, a low-load trainer session, rotation and actual share destinations on a physical device before relying on them.

## Verify without signing or installing

From this directory, use a Mac with Xcode and XcodeGen. Regeneration replaces local changes to the generated project.

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
mkdir -p .build
xcodegen generate
xcodebuild -project SihlRide.xcodeproj -scheme SihlRide \
  -sdk iphoneos -destination 'generic/platform=iOS' -configuration Release \
  -derivedDataPath "$PWD/.build/DerivedData" \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" \
  COMPILER_INDEX_STORE_ENABLE=NO SWIFT_TREAT_WARNINGS_AS_ERRORS=YES clean build
```

These optional offline checks use macOS WebKit, Swift and Node.js 22 or later. They require the sibling `studio/` source directory. They use synthetic packets and an in-memory WebKit page. They do not start a server, access devices or read saved rides.

```sh
mkdir -p .build
xcrun swiftc -swift-version 5 Ride/TrustedSite.swift Ride/DeviceRequest.swift \
  Tests/PolicyChecks.swift -o .build/policy-checks
.build/policy-checks
xcrun swiftc -swift-version 5 Ride/TrustedSite.swift Ride/DeviceRequest.swift \
  Tests/WebKitChecks.swift -o .build/webkit-checks
.build/webkit-checks
.build/webkit-checks --custom-port
xcrun swiftc -swift-version 5 Ride/TrustedSite.swift Ride/RideStore.swift Ride/LocalSite.swift Ride/OwnAI.swift \
  Ride/PhoneRemote.swift \
  Tests/AppChecks.swift -o .build/app-checks
.build/app-checks
xcrun swiftc -swift-version 5 -parse-as-library Ride/OwnAI.swift Tests/AIChecks.swift -o .build/ai-checks
.build/ai-checks
node --test Tests/Bridge.test.mjs
```
