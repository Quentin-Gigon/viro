# Releasing Viro

This guide is for the maintainer. It covers how the Viro app reaches riders, what works today and what an Apple Developer account adds.

| Where | Who gets it | State |
| --- | --- | --- |
| GitHub release, Mac `.dmg` | Anyone with a Mac | Works today. Until the app is signed with an Apple certificate, each rider allows it once in System Settings. |
| TestFlight | iPhone, iPad and Mac, up to 10,000 testers through one public link | Needs an Apple Developer account. The upload script is written but has not run yet. |
| App Store | Everyone | After TestFlight, once the app is stable. Needs App Review. |

## Publish a release

1. Move the **Unreleased** notes in `CHANGELOG.md` under a heading for the new version.
2. Tag the commit on `main` and push the tag:

   ```sh
   git tag v0.1.0
   git push origin v0.1.0
   ```

The **Release** workflow (`.github/workflows/release.yml`) runs the tests, builds the Mac app for Apple silicon and Intel and publishes a GitHub release with `Viro-0.1.0-mac.dmg` and its checksum. The same workflow builds the app on every pull request and keeps the `.dmg` as a workflow artifact, so you can try a change before releasing it.

The website follows by itself. The Release workflow starts the **Website** workflow, which reads the latest release from GitHub and puts its version and download link on the page (`site/release.py`). Only the texts about new features and courses in `site/index.html` need editing by hand.

To build the same file on your own Mac, with Xcode installed:

```sh
macos/release.sh 0.1.0      # writes dist/Viro-0.1.0-mac.dmg
```

The version is the tag without the `v`. The build number is the number of commits, so it rises with every release.

## Publish landscapes

The landscapes that `tools/survey/` builds are too large for git, about 400 MB. They are zip files in GitHub releases of their own. `studio/survey/packs.json` says which ones belong to this version of Viro, with their checksums, and `tools/landscapes.py` fetches them. The scripts that build the apps run it, so the landscapes are inside every app.

After you have built a landscape anew:

1. Pack it under a new tag, here `landscapes-2`. This writes the zip files and updates `packs.json`. Landscapes that have not changed are left out.

   ```sh
   python3 tools/landscapes.py --pack dist/landscapes landscapes-2
   ```

2. Publish the files. `--latest=false` keeps the newest version of the app on the download page.

   ```sh
   gh release create landscapes-2 dist/landscapes/*.zip --latest=false --title "Landscapes 2" \
     --notes "The landscapes of the courses. Viro fetches them by itself."
   ```

3. Commit `packs.json`. Keep the older releases, because older versions of Viro still fetch from them.

## What riders see without an Apple account

The Mac app is signed ad hoc. macOS cannot tell who made it, so the first time a rider opens it, macOS says it could not verify the app. The rider chooses **Done**, opens **System Settings → Privacy & Security** and chooses **Open Anyway**. The README and the release notes explain this. After that the app opens normally.

There is no way to offer an iPhone or iPad app for download without a paid account. Apple only installs apps from TestFlight, the App Store or Xcode. With a free Apple Account, `ios/install.sh` puts the app on a device connected to your own Mac. That app runs for 7 days and suits testing, not riders. See [ios/README.md](../ios/README.md#install-on-your-own-iphone-or-ipad).

## Join the Apple Developer Program

1. Enroll at [developer.apple.com/programs/enroll](https://developer.apple.com/programs/enroll/) as an individual. It costs USD 99 a year, or the local equivalent. Your Apple Account needs two-factor authentication. Approval usually takes a day or two.
2. As an individual, your legal name is shown as the seller on the App Store.

One membership covers the signed Mac download, TestFlight and the App Store.

## Set up signing once

After Apple approves the membership:

1. **Team ID.** Copy the ten-character team ID from [Membership details](https://developer.apple.com/account#MembershipDetailsCard).
2. **Developer ID certificate**, for the Mac download. In Xcode, open **Settings → Accounts → Manage Certificates**, press **+** and choose **Developer ID Application**. In Keychain Access, export that certificate with its private key as a `.p12` file with a password.
3. **App Store Connect API key**, for notarizing and for TestFlight uploads. In [App Store Connect](https://appstoreconnect.apple.com/access/integrations/api), open **Users and Access → Integrations → App Store Connect API**, create a team key with the **Admin** role and download the `.p8` file. Note the key ID and the issuer ID. Apple lets you download the file only once.
4. **App record.** In [Certificates, IDs & Profiles](https://developer.apple.com/account/resources/identifiers/list), register the bundle ID `io.github.quentin-gigon.viro`. In App Store Connect, create a new app for iOS and macOS with that bundle ID. The name must be unique on the App Store. If **Viro** is taken, choose another store name, such as **Viro Ride**. The name under the icon stays Viro.
5. **GitHub secrets.** Add these to the repository (**Settings → Secrets and variables → Actions**, or `gh secret set`):

   | Secret | Value |
   | --- | --- |
   | `DEVELOPER_ID_P12` | The `.p12` file, base64 encoded: `base64 -i DeveloperID.p12` |
   | `DEVELOPER_ID_PASSWORD` | The password of the `.p12` file |
   | `ASC_KEY_P8` | The contents of the `.p8` file |
   | `ASC_KEY_ID` | The key ID |
   | `ASC_ISSUER` | The issuer ID |
   | `APPLE_TEAM_ID` | The team ID |

From the next tag on, the workflow signs and notarizes the Mac app, so it opens with a double-click, and sends the iPhone, iPad and Mac builds to TestFlight. Nothing else changes.

The bundle ID is permanent once a build is uploaded. Changing it later makes a new app, and riders lose the rides saved in the old one. To use another ID, set `VIRO_BUNDLE_ID` before the first upload and change the default in `macos/release.sh` and `ios/release.sh`.

To do the same from your own Mac:

```sh
export VIRO_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export VIRO_ASC_KEY=~/keys/AuthKey_XXXXXXXXXX.p8 VIRO_ASC_KEY_ID=XXXXXXXXXX VIRO_ASC_ISSUER=…
macos/release.sh 0.1.0                      # signed and notarized .dmg
VIRO_TEAM_ID=TEAMID ios/release.sh 0.1.0    # iPhone, iPad and Mac builds to TestFlight
```

`ios/release.sh` has not run against a real account yet. Read its output on the first upload.

## TestFlight

1. After an upload, the build appears in App Store Connect under **TestFlight** once Apple has processed it.
2. **Internal testers** (people in your App Store Connect team) can install it straight away.
3. For everyone else, create an **external group**, add the build and fill in **Test Information**: what to test, a feedback email and a contact. The first build of each version goes through a short Beta App Review, usually within a day.
4. Turn on the group’s **public link** and put it in the README under **Download the app**.

Riders install Apple’s TestFlight app and open the link. A build stays valid for 90 days, so upload a new one before the old one runs out.

## App Store

When the TestFlight builds are stable, submit the same build for review. You need:

- Screenshots for iPhone, iPad and Mac, a description, keywords and a support address (the GitHub issues page works).
- A privacy policy page at a public address. A page in this repository published with GitHub Pages is enough.
- **App Privacy** answers: Viro’s makers collect no data. If a rider connects their own AI, the app sends that provider a summary of their rides when they ask (see [ai-coach.md](ai-coach.md)). Check how Apple wants that declared, and that the consent shown before connecting is enough.
- Category **Health & Fitness**, price free.
- Review notes that say the app needs a Bluetooth smart trainer, and that **Preview** shows a full ride without one.

Points a reviewer may raise:

- **Other companies’ names.** The app mentions Zwift, Wahoo and Strava to describe which hardware works. Keep it to plain statements of compatibility, and use none of their logos or artwork.
- **Use my own server.** This lets the app show web pages from a server the rider chooses, with access to the paired trainer. If Apple objects, remove that option from the store build. The rides inside the app do not depend on it.

## Not done yet

- The downloaded, sandboxed Mac app has had one ride on a real trainer: a 45-minute workout in ERG on a Wahoo KICKR CORE on 2 January 2027, with the app showing the pages of a Viro server. Everything else, including a ride with the app on its own, has only run against simulated devices.
- **Send to Strava** does not work in the app. Strava’s sign-in needs a secret that cannot ship inside an app, and a new Strava API app only accepts its owner until Strava approves it for more athletes. It needs a small hosted sign-in service and Strava’s approval.
- A coach’s sessions need Viro’s server and are hidden in the app. The phone remote works in the app over the same Wi-Fi (`ios/Ride/PhoneRemote.swift`), which is why the Mac app has the `network.server` entitlement.
