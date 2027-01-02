# Developer guide

Viro is a plain web app with a small Python server. There is no build step and no package install for the app itself.

## How it fits together

| Part | What it does |
| --- | --- |
| `bridge/server.py` | Python standard-library HTTP server. Listens on `127.0.0.1:8791`, serves `studio/` and a small JSON API (`/api/agenda`, `/api/ride`, `/api/live`, `/api/screen`, `/api/press`, `/api/feedback`, `/api/strava/*`, `/api/health`). Optional owner-only access through Tailscale Serve. |
| `bridge/store.py` | SQLite storage for dated plans and completed rides, in `SIHL_HOME` (default `~/Library/Application Support/SihlRide`). |
| `bridge/coach.py`, `bridge/coach_report.py` | Command line for a coach to publish dated sessions, and a read-only adapter to merge rides into other records. See [coach.md](coach.md). |
| `bridge/ai.py` | The rider’s own ChatGPT or Claude: keeps the key or sign-in and asks the questions. See [ai-coach.md](ai-coach.md). |
| `bridge/private_config.py` | Writes the private config (`private.json`) for Tailscale access, keeping any `strava` section. |
| `studio/` | The app: ES modules, CSS, fonts, course data and vendored Three.js. `app.mjs` is the entry point. `bluetooth.mjs` handles FTMS and Cycling Power, `zwift.mjs` the experimental Zwift virtual shifting, `controls.mjs` the handlebars, `actions.mjs` what every button, key and phone control does, `session.mjs` the ride clock and its pauses, `ride.mjs` the ride screen, `remote.mjs` the phone remote, `lobby.mjs` the home screen as the phone sees it, `export.mjs` FIT and TCX, `strava.mjs` uploads, `ai.mjs` the rider’s own AI as a coach, `camera.mjs` the views, `figure.mjs` the rider (`rider.mjs` until it has loaded), `ghost.mjs` the best ride as a ghost. `landscapes.mjs` picks the landscape of a course: from survey data in [`survey/`](../studio/survey/README.md) and `field/`, or drawn by `scenery.mjs`. `programs.mjs` keeps the ride going while the graphics card gets ready for them. |
| `studio/sw.js` | Service worker for offline preview. Its asset list is stamped by `tools/stamp_cache.py`. |
| `Start Viro.command` | Mac double-click launcher. |
| `macos/` | `build.sh` builds the bicycle menu-bar host (`~/Applications/Viro.app`), which starts and stops the server. `build_rider.sh` builds Viro Rider, a local Mac build of the app. `release.sh` builds the Mac app people download. See [release.md](release.md). |
| `ios/` | The Viro app for iPhone, iPad and Mac (Mac Catalyst). It carries `studio/` inside it and serves it at `viro://app/` (`LocalSite.swift`), with its own ride log (`RideStore.swift`) that follows `bridge/store.py`. It can also show your own server. `install.sh` puts it on your own iPhone or iPad, and `release.sh` uploads it to TestFlight. See [ios/README.md](../ios/README.md). |
| `tests/` | Python and Node unit tests, Playwright browser tests and a simulated trainer (`fake-bluetooth.js`). |
| `tools/` | Course builder, poster illustrations, cache stamping and the README’s controls table. `tools/survey/` builds the landscapes, `tools/landscapes.py` fetches them ready-made, and [`tools/rider/`](../tools/rider/README.md) builds the rider. |

### The landscapes

The landscapes in `studio/survey/<course>/` are not in git. `python3 tools/landscapes.py` fetches them (about 400 MB). Without them the courses have drawn scenery, and the tests of the landscapes are skipped. [release.md](release.md#publish-landscapes) says how to publish new ones.

### Adding or changing a control

`studio/actions.mjs` is the only list of what a rider can do during a ride and which button, key or phone control does it. The handlebars, the keyboard, the phone remote, the **Controls** screen and the README read it. After a change, run `node tools/controls_table.mjs` to update the README. A phone may only press what fits the ride, or the home screen before it, at that moment: that rule is in `Live.PRESSES` in `bridge/server.py` and in `LiveRide.presses` in `ios/Ride/PhoneRemote.swift`, and the tests check that the two agree.

`GET /api/live` answers with the ride or preview that is open, and with `null` when nobody is riding, so a script can use it to find a quiet moment for an update or a restart. `GET /api/screen` is for the phone and also shows the home screen before a ride.

### Adding a course

`tools/build_routes.py` turns a road line from BRouter and a national height model into `studio/routes/<id>.json`. `tools/land_use.py` finds the vineyards, villages, woods, lava and sea beside that road for the drawn scenery. The [landscape guide](../studio/survey/README.md) says how to build a landscape from survey data. Without one, the course rides through drawn scenery. A course also needs a picture (`tools/illustrate.py`), road signs (`studio/landmarks.mjs`) and a place in three lists: `ROADS` in `studio/routes.mjs`, `COURSES` in `bridge/store.py` and `courses` in `ios/Ride/RideStore.swift`. `tests/routes.test.mjs` says what is missing. Sources and credits belong in [SOURCES.md](../studio/routes/SOURCES.md).

### Origins

Viro started as a fork of Jamie Marsland’s [Golden Hour Ride](https://github.com/jamiemarsland/golden-hour-ride). Its original single-page app, sounds, textures, phone-shifter relay and trailer tooling are not part of Viro and were removed from the tree on 2026-12-19. They remain in the git history and in the upstream repository.

## Run from source

```sh
python3 bridge/server.py            # then open http://localhost:8791/ in Chrome or Edge
```

Python 3.9 or newer with time zone data is enough. Use `--port` for another port and `SIHL_HOME=/some/folder` for a throwaway data folder, so a test never touches your real rides. `Start Viro.command` honours the same overrides, plus `VIRO_PORT`, `VIRO_PYTHON` and `VIRO_OPEN=0` (do not open a browser):

```sh
VIRO_PORT=8800 SIHL_HOME="$(mktemp -d)" VIRO_OPEN=0 zsh "Start Viro.command"
```

**Preview** in the app runs a ride without a trainer and never writes it. For a full pairing flow without hardware, the browser tests inject `tests/fake-bluetooth.js`, a simulated KICKR with FTMS, Cycling Power, a heart-rate strap and the Zwift service.

### Windows and Linux

There is no launcher yet. `python3 bridge/server.py` should run on Linux. On Windows, Python has no built-in time zone data, so run `py -m pip install tzdata` first, then `py bridge\server.py`. Neither has been tested. The data folder defaults to the same `Library/Application Support/SihlRide` path under your home folder on every system. Set `SIHL_HOME` to choose another.

## Tests

Run these from the project root with Python 3.9+ and Node.js 22+.

```sh
python3 -m unittest discover -s tests
node --test tests/*.test.mjs ios/Tests/Bridge.test.mjs
python3 tools/build_routes.py --check
python3 tools/stamp_cache.py --check
```

On a Mac, `tests/test_app_store.py` also builds the app’s ride log with Swift and checks that it accepts, refuses and summarises rides exactly as `bridge/store.py` does. If you change one, change the other. The [Apple guide](../ios/README.md) lists the app’s other offline checks.

Run `python3 tools/stamp_cache.py` after editing files in `studio/`, so the service worker picks them up.

The browser tests use Playwright, real Chromium, the simulated trainer and temporary databases. They need no Bluetooth equipment. Keep the virtual environment outside the repository, or use `.venv/`, which is ignored.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser_smoke.py
.venv/bin/python tests/ai_smoke.py
.venv/bin/python tests/scenery_smoke.py
```

`tests/reconnect.test.mjs` runs dropouts and reconnecting against the same simulated devices in Node, in under a second. `browser_smoke.py` rides through them in the browser and takes about three minutes. Use `CHROMIUM_BIN` to override the test browser executable. [verify_fit.py](../tests/verify_fit.py) validates exports against the Garmin FIT SDK and XML schemas. The [Apple guide](../ios/README.md) covers native builds and tests. Course rebuild instructions are [with the data](../studio/routes/SOURCES.md) and [scenery notes](../studio/field/BUILDINGS.md). [The poster generator](../tools/illustrate.py) uses Pillow and NumPy.

## Private hosting, coach and Strava

- [Coach delivery and private hosting](coach.md): dated sessions, the menu-bar host, Tailscale access.
- [Phone remote](phone-remote.md)
- [Send to Strava](strava.md)
- [Your own AI as a coach](ai-coach.md)

## Background

- [Research and alternatives](research.md): other open-source trainer apps and protocol notes.
- [Lessons from indoor cycling discussions](rider-feedback.md): what riders struggle with in other apps, and what to test.

## Names you will see in the code

Viro was called Sihl Ride for a while. Internal identifiers keep that name so existing installs, saved settings and the coach link keep working: the data folder `SihlRide`, the `SIHL_HOME` and `SIHL_TIMEZONE` variables, `sihl-` browser storage keys, the Xcode project and target `SihlRide`, and the bundle identifiers `local.sihlride.host` and `org.sihlride.rider`. Renaming them needs a migration.
