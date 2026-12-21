# How Viro rides, saves and records: the details

The [README](../README.md) covers a first ride. This page holds the finer points for riders who want to know exactly what Viro does.

## Trainer modes

- **Flat road** keeps terrain resistance off. Use the gears to follow targets yourself. Virtual speed still follows the terrain.
- **Terrain** adds a configurable share of the road gradient. **Ride settings → Hill feel** controls how much. The simulation limits requested gradients to −5% to +8%.
- **ERG** asks the trainer to hold a structured power target. Start spinning before adding resistance. Power ramps in gently. Low cadence or missing power pauses the session. ERG is only offered as a starting mode on a workout with a power target in every block.

### Switching ERG during a ride

The **ERG** button beside the gears, the **E** key and the phone remote switch ERG on or off at any time in a ride, except in **Sensors only** mode, where Viro never controls the trainer. Coach-suggested easy days are no exception: the switch works there too.

- **ERG on** holds the current workout step’s target. In a ride or step without a target, it holds the average of your last few seconds of power, rounded to 5 W, at least 100 W (and at most 800 W; a coach’s ceiling is only an alert). The − and + buttons then change that target by 5 W.
- **ERG off** rides with gears on the ride’s road, starting from a light gear. A ride that started in ERG continues as Flat road. Workout targets stay on screen as guidance.
- Each switch first releases the trainer (level road, easiest Zwift gear), then takes it again in the new mode, the same way as pause and resume. ERG eases in from a light load.
- The choice lasts for that ride. A saved ride keeps the mode it started in.
- **Sensors only** records without changing trainer resistance. A trainer that reports Cycling Power without an FTMS control point uses this mode.

Preview has no trainer output. Power and heart-rate ceilings in flat mode are alerts. A rider can exceed those numbers by pedalling harder. Stop for pain or an unexpected resistance change. Bluetooth interruptions can leave a trainer at its previous setting. Give it time to release before resuming.

## Gears

A trainer that answers on Zwift’s own Bluetooth service (Zwift Hub, KICKR CORE with Zwift Cog) gets 24 virtual gears: Viro sends a gear ratio and the road slope, like Zwift’s virtual shifting. This is **experimental** and so far tested only against a simulated trainer. The Zwift protocol is unofficial and reverse engineered from public descriptions.

Other trainers, or a trainer that does not answer, get 18 simulated gears, sent as FTMS slope offsets. If the Zwift service stops answering mid-ride, Viro switches to simulated gears without pausing. **Ride settings → Simulated gears only** forces simulated gears. ERG always uses FTMS.

## Devices

**Devices** pairs an optional Bluetooth heart-rate strap and compatible Zwift Ride or OpenBikeControl buttons. On Zwift Ride bars, the shifters change gear and the Y button changes the camera view. Cadence comes from the trainer when available. Button firmware varies.

## Scenery and performance

**Ride settings → Scenery → Automatic** uses lighter 3D on phones, tablets and narrow windows. The camera follows the screen refresh rate between confirmed positions. Reduce Motion (a system accessibility setting) removes camera sway and wind effects, and cuts between camera views instead of swooping. On a slower computer try **Light 3D** or **Map and workout only**. Scenery settings have no effect on the trainer or the recording clock.

## Courses

- Zürich Lakefront runs from Bürkliplatz to Küsnacht and back. Buchenegg and Furka are one-way climbs. The courses repeat from the start when you reach the end. Aurora Valley is a fictional loop under the northern lights.
- The three Swiss maps, distances, climbing profiles and grades use [OpenStreetMap and swisstopo data](../studio/routes/SOURCES.md). Landmarks are approximate. The imagery and bends are artistic, and the app provides no outdoor navigation.
- **Import GPX** takes a continuous track of 100 m to 600 km, with no gap over 3 km. The coordinates stay in the browser tab. Without complete elevations the route is flat. A ride saves its course name and virtual altitude.

## Workouts

**Workouts** contains a library, a block editor and a ZWO importer and exporter. Supported blocks include warm-ups, constant power, ramps, repeated intervals, free riding and cool-downs. Opening cues are carried across. Unsupported block types are reported. Confirm your FTP before importing or exporting percentage-based workouts. A [local coach](coach.md) can suggest sessions in fixed watts. Library workouts can be ridden on any day, whatever the coach suggests.

**Ride settings** control rider mass, FTP, hill feel, scenery quality, chimes, spoken cues, the previous-ride gap and phone remote access. These settings and personal workout templates live in this browser. Turn off spoken cues if you prefer to avoid system speech services.

## Saving

Rides are saved on the computer that runs the Viro server, in `~/Library/Application Support/SihlRide/rides.sqlite` by default. (SihlRide is Viro’s former name. The folder keeps it so existing installs keep working.) Set `SIHL_HOME` to choose another private folder. The server uses Europe/Zurich for plan dates. Set `SIHL_TIMEZONE` to choose another IANA time zone. Protect this folder and use a personal browser profile. The server listens only on this computer (loopback) and trusts anyone using it. Do not expose its port publicly.

The browser stores an interrupted ride in IndexedDB roughly every ten active seconds and on pause. Open **History** to save a partial activity, or resume the same eligible ride after reconnecting. Resume requires the same day, course and prescription. A changed plan, a skipped block or a temporary GPX route leaves only the partial-save option. Clearing browser data removes unsent copies.

**Delete ride**, on the ride summary and on a ride opened from **History**, removes a saved ride from the server’s log and the coach’s history, and drops any local copy. Rides already on Strava stay there. If a finish happens while the server is unreachable, the browser retries when it reconnects or when you next open the app. A fresh live start checks the server. The optional service worker stores only public app assets for offline preview.

Viro pauses a ride by itself when you stop pedalling: after 6 seconds without power, or 2 seconds in ERG, where a cadence under 50 rpm also pauses it. It cannot do so in the first 10 seconds after you start or restart. Start pedalling again and the ride carries on; in ERG, spin above 50 rpm first. You can also press **Resume** on the rider screen or the phone remote. To always resume by hand, switch off **Carry on by pedalling after an auto-pause** in **Ride settings**. A pause you chose, a lost power signal and the **Finish ride?** question always wait for **Resume**.

Hiding the page (switching tabs, minimising, closing the laptop lid) pauses a live ride. Leaving the page asks for confirmation and releases the trainer.

## Ride data and files

The ride log uses one sample per active second. Average power includes recorded zeros. Time on target means within 10 W or 10%, whichever is greater. Normalised power uses the fourth-power mean of 30-second rolling power, with a fresh window after interruptions. Speed, distance and ascent are virtual. The app never fabricates missing heart rate or cadence.

FIT is the main ride file: Strava files it as a Virtual Ride (cycling, virtual activity) and Garmin Connect as virtual cycling. TCX remains for other tools. Rides on the three Swiss courses carry the course’s map positions by default, so Strava and Garmin draw the route. Turn off **Ride settings → Add the Swiss course map to ride files and Strava** to leave them out. They are public course coordinates, never your location. A course repeated past its end jumps back to the start. Aurora Valley and imported GPX rides have no positions. Both formats omit hardware serials. Uploads happen only when you press **Send to Strava** or upload a file yourself. Garmin Connect acceptance and hardware-specific behaviour still need a real-device check.
