# Viro

A self-hosted indoor cycling app with Swiss roads, guided workouts, Bluetooth trainer control and a phone remote. Ride on your own or let a local coach deliver a dated session. The app works without a subscription, cloud account or AI key.

![A demo ride along Lake Zürich with live power, a map and a workout timeline](docs/images/zurich.webp)

## First ride

You need Python 3.9 or newer with time zone data. The web app and server have no additional runtime dependencies.

1. On Mac, double-click **Start Viro.command**. On any supported computer you can also run `python3 bridge/server.py` from this folder.
2. Open [localhost:8791](http://localhost:8791/) in Chrome or Edge on the computer beside your trainer. Leave the server running. **Preview** works without a trainer and never writes a ride.
3. For your first hardware check, choose **Flat road**. Close other training apps. Pedal to wake the trainer, select **Connect trainer** and choose your KICKR or another compatible trainer. Confirm the device name. The timer waits for measured power. A paired trainer can take you straight into the session.
4. Pedal gently. Check power and cadence. Try one easier shift, pause and check that resistance releases. If the connection drops or resistance feels wrong, stop pedalling. On a session shorter than a minute, use **Finish ride → Discard short pairing test** twice to keep a setup test out of the log.
5. To keep a ride, use **Finish ride → Finish & save**. Add effort, back comfort and a short note. Open **History** to inspect the power trace, step averages or download FIT and TCX.

[Home screen](docs/images/home.webp) · [Phone layout](docs/images/aurora.webp) · [Apple clients](ios/README.md) · [Coach and private hosting](docs/coach.md) · [Research and alternatives](docs/research.md)

### Riding

- **Flat road** keeps terrain resistance off. Use the gears to follow targets yourself. Virtual speed still follows the terrain.
- **Terrain** adds a configurable share of the road gradient. The settings screen controls hill feel. The simulation limits requested gradients to −5% to +8%.
- **ERG** asks the trainer to hold a structured power target. Start spinning before adding resistance. Power ramps in gently. Low cadence or missing power pauses the session. Only use ERG on a suitable workout with targets in every block.
- **Sensors only** records without changing trainer resistance. A trainer exposing Cycling Power without an FTMS control point uses this mode.
- **Devices** pairs an optional Bluetooth heart-rate strap and compatible Zwift Ride or OpenBikeControl buttons. On Zwift Ride bars, the Y button changes the camera view. Cadence comes from the trainer when available. Button firmware varies.
- **Gears.** A trainer that answers on Zwift’s own Bluetooth service (Zwift Hub, KICKR CORE with Zwift Cog) gets 24 virtual gears: Viro sends a gear ratio and the road slope, like Zwift’s virtual shifting. Other trainers, coach-limited rides, or a trainer that does not answer get 18 simulated gears as FTMS slope offsets. If the Zwift service stops answering mid-ride, Viro switches to simulated gears without pausing. **Ride settings → Simulated gears only** forces the old behaviour. ERG always uses FTMS. The Zwift protocol is unofficial and reverse engineered. Check it on your own trainer first.

| Control | Action |
| --- | --- |
| Left and right arrows or − and + | Shift easier or harder, or change the ERG target by 5 W |
| Space or Escape | Pause. Resume on the rider screen. |
| H | Hide or show panels |
| F | Full screen when the browser supports it |
| C, or 1 to 5 | Change the camera: behind the rider, rider’s eyes, side, front or drone. The camera button does the same. Viro remembers the view on this device. |
| Phone remote | Read power, targets and timing, shift, pause or change the camera view from a second screen |

Preview has no trainer output. Power and heart-rate ceilings in flat mode are alerts. A rider can exceed those numbers by pedalling harder. Stop for pain or an unexpected resistance change. Bluetooth interruptions can leave a trainer at its previous setting. Give it time to release before resuming.

**Ride settings → Scenery → Automatic** uses lighter 3D on phones, tablets and narrow windows. The camera follows the screen refresh rate between confirmed positions. Reduce Motion removes camera sway and wind effects, and cuts between camera views instead of swooping. On a slower computer try **Light 3D** or **Map and workout only**. Scenery settings have no effect on the trainer or recording clock.

### Courses and workouts

- Zürich Lakefront runs from Bürkliplatz to Küsnacht and back. Buchenegg and Furka are one-way climbs. The courses repeat from the start when you reach the end. Aurora Valley is a fictional loop under the northern lights.
- The three Swiss maps, distances, climbing profiles and grades use [OpenStreetMap and swisstopo data](studio/routes/SOURCES.md). Three.js renders an original moving illustration. Landmarks are approximate. The imagery and bends are artistic, and the app provides no outdoor navigation.
- **Import GPX** uses a continuous track of 100 m to 600 km. The coordinates stay in the tab. Without complete elevations the route is flat. A ride saves its course name and virtual altitude.
- **Workouts** contains a library, a block editor and a ZWO importer. Supported blocks include warm-ups, constant power, ramps, repeated intervals, free riding and cool-downs. Opening cues are carried across. Unsupported block types are reported. Confirm your FTP before importing or exporting percentage-based workouts. A local coach can prescribe fixed watts.
- **Ride settings** control rider mass, FTP, hill feel, scenery quality, chimes, spoken cues, the previous-ride gap and remote access. These settings and personal workout templates live in this browser. Turn off spoken cues if you prefer to avoid system speech services.

### Saving and privacy

Sessions stay in `~/Library/Application Support/SihlRide/rides.sqlite` on the host by default. Set `SIHL_HOME` to choose another private directory. The server uses Europe/Zurich for plan dates. Set `SIHL_TIMEZONE` to choose another IANA time zone. Protect this folder and use a personal browser profile. The HTTP server binds to loopback and trusts people using that computer. Do not expose its port publicly.

The browser stores an interrupted ride in IndexedDB roughly every ten active seconds and on pause. Open **History** to save a partial activity or resume the same eligible ride after reconnecting. Resume requires the same day, course and prescription. A changed plan, skipped block or temporary GPX leaves the partial-save option. Clearing browser data removes unsent copies. If a finish happens offline, the browser retries when it reconnects or you next open the app. A fresh live start checks the server. The optional service worker stores only public app assets for offline preview.

The ride log uses one sample per active second. Average power includes recorded zeros. Time on target means within 10 W or 10%, whichever is greater. Normalised power uses the fourth-power mean of 30-second rolling power, with a fresh window after interruptions. Speed, distance and ascent are virtual. The app never fabricates missing heart rate or cadence. FIT is the main ride file: Strava files it as a Virtual Ride (cycling, virtual activity) and Garmin Connect as virtual cycling. TCX remains for other tools. Rides on the three Swiss courses carry the course's map positions by default, so Strava and Garmin draw the route. Turn off **Ride settings → Add the Swiss course map to ride files and Strava** to leave them out. They are public course coordinates, never your location. A course repeated past its end jumps back to the start. Aurora Valley and imported GPX rides have no positions. Both formats omit hardware serials. Uploads happen only when you press **Send to Strava** or download a file yourself. Garmin Connect acceptance and hardware-specific behavior require a real-device check.

### Strava

**Send to Strava** appears on the ride summary once the server has a Strava API app. It uploads the FIT file named "Viro: {course}" and marks it as a Virtual Ride. If Strava refuses that update, the summary tells you. The first time, a small window opens for Strava's sign-in. The sign-in key stays in that browser. The server only holds the app's client secret and swaps sign-in codes for keys at `/api/strava/config`, `/api/strava/start` and `/api/strava/token`. It keeps no rider data. With no keys the routes report "not configured" and the button stays hidden.

1. At [strava.com/settings/api](https://www.strava.com/settings/api), create an API application. Set **Authorization Callback Domain** to your Mac's Tailscale name without the port, for example `your-mac.your-tailnet.ts.net`. Strava always allows `localhost`. Viro sends riders back to `https://<tailscale name>:<port>/strava.html` or `http://localhost:8791/strava.html`, depending on the address you opened it at.
2. Add a `strava` section to the private config, `~/Library/Application Support/SihlRide/private.json` (or `$SIHL_HOME/private.json`). Keep the other keys and the file's 600 mode:

   ```json
   {
     "domain": "…", "owner": "…", "linked": false, "defaults": {},
     "strava": { "client_id": "12345", "client_secret": "<40-character secret from the Strava API page>" }
   }
   ```

   `bridge/private_config.py` keeps this section when it rewrites the file.
3. Restart the Viro server. The menu bar app and **Start Viro.command** pass this file with `--config`. The server then prints "Strava uploads are set up."

## Development

Run these from the project root with Python and Node.js 22+.

```sh
python3 -m unittest discover -s tests
node --test tests/*.test.mjs ios/Tests/Bridge.test.mjs
python3 tools/build_swiss_routes.py --check
python3 tools/stamp_cache.py --check
```

Run `python3 tools/stamp_cache.py` after editing the public assets. The optional browser tests use Playwright and temporary databases. They do not need Bluetooth equipment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser_smoke.py
.venv/bin/python tests/scenery_smoke.py
```

Use `CHROMIUM_BIN` to override the test browser executable. See [the export verifier](tests/verify_fit.py) for Garmin SDK and XML schema validation. The [Apple guide](ios/README.md) covers native builds and tests. Course rebuild instructions are [with the data](studio/routes/SOURCES.md). [The poster generator](tools/illustrate.py) uses Pillow and NumPy.

## Credits and licensing

This project builds on Jamie Marsland’s [Golden Hour Ride](https://github.com/jamiemarsland/golden-hour-ride). Its original app and documentation remain available in the upstream repository and the full checkout. This source bundle needs only the Viro files.

The Viro code and original artwork use the [MIT licence](LICENSE). Keep the [attributions](studio/credits.txt), included dependency licences and [separate course data terms](studio/routes/SOURCES.md) with copies. Third-party product names identify compatible equipment or file formats. This is an independent project.
