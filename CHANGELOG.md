# Changelog

All notable changes to Viro are listed here. Dates are in YYYY-MM-DD format.

## Unreleased

## 2026-12-21: Viro 0.1.1

### On the bike

- **A ride that paused itself carries on when you pedal again.** Stop pedalling and Viro still pauses, but you no longer have to reach the screen: start pedalling and the ride restarts. A pause you chose, a lost signal and the **Finish ride?** question still wait for **Resume**. To go back to resuming by hand, switch off **Carry on by pedalling after an auto-pause** in **Ride settings**.
- **Resume from the phone remote.** When the ride is paused, the phone shows why and a **Resume ride** button.
- Viro cannot auto-pause in the first 10 seconds after you start or restart, so you have time to get pedalling.
- **Fixed: no ride opened in the 0.1.0 app.** **Start ride** and **Preview** went back to the home screen with “Can’t find variable: s”. The same happened in the browser with **Allow phone remote during rides** on. If you stay on 0.1.0, open **Ride settings** and choose **Save settings** once.

### The Viro app

- The checks that run before every release now open a preview ride inside the app.
- `ios/install.sh` puts Viro on your own iPhone or iPad from a Mac with Xcode, with a free Apple Account. The app then runs for 7 days. See [ios/README.md](ios/README.md#install-on-your-own-iphone-or-ipad).

## 2026-12-20: Viro 0.1.0, the first app

### The Viro app

- **A Mac app you can download.** Viro now comes as an app that rides on its own: no Chrome, no Terminal, no server. Download it from the [releases page](https://github.com/Quentin-Gigon/viro/releases/latest). The same app builds for iPhone and iPad and will come to TestFlight and the App Store.
- The app holds the courses, workouts, gears, ERG, ride history and file exports, and saves rides on the device. The phone remote, sessions from a coach and Send to Strava still need Viro’s server, so the app hides them.
- The app can still show your own Viro server: **Command-comma** (or a two-finger double-tap) → **Use my own server…**. **Ride on this device** goes back.
- In the app, **Licences and credits**, **Course sources** and the map credits now open when tapped.

### After the ride

- **Send to Strava** shows why Strava refused a ride, in Strava’s own words, and offers the next step: connect again, try again, or upload the FIT by hand. Refusals are also written to the server log, without keys or ride data.
- A ride Strava already has counts as sent. Saved rides can be sent or retried from **History**.
- **Ride settings** shows the connected Strava account, with **Connect again** and **Disconnect Strava** (which revokes Viro’s access at Strava).
- Viro now also asks Strava for the optional “View data about your private activities” permission, so uploads can be marked as a Virtual Ride when activities are private by default. Only “Upload your activities” is required.
- **Send to Strava** no longer flags a ride on a surveyed course (Zürich, Buchenegg, the Furka Pass) as a trainer ride, so Strava shows it as a Virtual Ride with its map and elevation. Rides without course positions, such as Aurora Valley, keep the trainer flag.

## 2026-12-19: first public build

The first build published as its own project, based on the Zürich integration build.

### Riding

- A visible rider on a road bike, with legs that follow your real cadence, and five camera views: behind, rider’s eyes, side, front and drone. **C** or **1** to **5** change the view, and so do the camera button, the phone remote and the Y button on Zwift Ride bars.
- Experimental Zwift-style virtual shifting: 24 virtual gears on trainers that answer on Zwift’s Bluetooth service (Zwift Hub, KICKR CORE with Zwift Cog). Tested only against a simulated trainer so far. Other trainers keep 18 simulated gears, and Viro falls back to them without pausing.
- Swiss courses on surveyed terrain, with mapped buildings and trees: Zürich Lakefront, Buchenegg and the Furka Pass, plus the fictional Aurora Valley.
- Workouts library, block editor, ZWO import and export, ERG, Terrain, Flat road and Sensors only modes, GPX route import.
- Switch ERG on or off during any ride with the ERG button, the **E** key or the phone remote. In a ride without targets, ERG holds your recent power (at least 100 W), adjustable in 5 W steps. Not available in Sensors only mode.
- The coach suggests, the rider decides: a coach’s session never blocks, locks or limits a ride. Start is always available, every mode, both gear systems and the ERG switch work on coach-limited days, and the coach’s power ceiling and heart-rate limit are alerts only. Rest, pending, other-sport and already-logged days show as suggestions.
- Phone remote for shifting, pausing, switching ERG and changing the view.

### After the ride

- FIT export as a virtual cycling activity, so Strava files it as a Virtual Ride. TCX stays as a second format.
- The Swiss courses’ map positions are included in ride files by default, so Strava and Garmin draw the route. A ride setting turns this off.
- **Delete ride** on the ride summary and in History. It also removes the ride from the coach’s history.
- Optional **Send to Strava** from the local server, with your own Strava API app.

### Project

- New README for riders, a developer guide and docs for the phone remote and Strava.
- Contributing guide, issue forms and a pull request template.
- The original Golden Hour Ride app (its page, sounds, textures, phone relay, deploy script and trailer tooling) is no longer in the tree. Viro never loaded it. It stays in the git history and upstream.
- **Start Viro** explains what to do when Python is missing and suggests Chrome or Edge.
