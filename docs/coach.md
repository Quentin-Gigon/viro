# Coach delivery and private hosting

## Single-rider setup

Start with the local server and the workout library. A coach integration is optional. **The coach suggests, the rider decides:** nothing a coach publishes can block, lock or limit a ride. Start is always available, and the rider can choose any mode, gear system, ERG setting or workout. It uses the same local SQLite database as the server. Keep its folder private. Never serve the checkout, personal home directory or coach files over HTTP.

To run a local setup on a Mac with a bicycle icon in the menu bar, build the host with `macos/build.sh`, then open `~/Applications/Viro.app`. Keep this checkout at its current path. Quit the terminal server first if it already occupies port 8791. The menu app starts a Python child, provides links and stops it when you quit. Open it again after restarting the computer. No login item is created.

## Send a dated workout

Run the CLI from the project root. Use the same `SIHL_HOME` and `SIHL_TIMEZONE` as the server. The following values illustrate syntax. Adapt workouts and ceilings to the rider.

```sh
python3 bridge/coach.py ride tomorrow "Easy spin" \
  "300@85-105/Warm-up/Relax your grip." \
  "900@115/Easy/Keep it conversational." \
  "300@105-85/Cool-down" \
  --route zurich --mode guided --cap 125 --limited \
  --cadence 80-95 --hr-limit 140 --pending \
  --note "Easy effort throughout."
python3 bridge/coach.py show tomorrow
```

Each quoted step uses seconds, watts, a name and an optional spoken cue. Use a hyphen between the starting and ending watts for a ramp. The course is `zurich`, `leman`, `bielersee`, `buchenegg`, `chasseral`, `scheidegg`, `tremola`, `alpine` (the Furka Pass), `lanzarote` or `aurora`. Modes are `guided`, `erg`, `terrain` and `observe`. A limited session requires an explicit watt ceiling and guided or observe mode. In the app it is advice, never a lock: home says “Coach suggests an easy, shorter ride…”, the ceiling and heart-rate limit show as alerts, and the rider can still pick any mode, ERG, virtual gears, hills, skipping and any other workout. Rest, other-sport, pending and already-logged days also show as suggestions; Start stays available and every ride still reaches the coach’s history.

For a weekly plan, publish each date separately as `YYYY-MM-DD`. Bike sessions can be marked pending until the morning review. To clear an unchanged pending ride on its actual date, run the first command below. For a changed workout send the entire new prescription. Omit `--pending` after clearance. Use one of the other commands to replace the ride with a rest or non-bike decision.

```sh
python3 bridge/coach.py approve today
python3 bridge/coach.py rest today "Recovery day" --note "No bike session."
python3 bridge/coach.py other today "Swim" --note "Follow the pool plan."
```

Only one decision is current per day. Edits keep the original session ID so a saved effort still counts after a wording change. An explicitly separate second session can use `--slot 2`. A pending decision cannot be approved for another date. A rest or other decision removes all executable steps. The app rereads the agenda on open, foreground return, periodic refresh and live start. A plan change never silently alters resistance during an ongoing ride.

For programmatic use, pipe a UTF-8 JSON object to `python3 bridge/coach.py json`. The following example shows a pending session.

```json
{
  "date": "2030-04-07",
  "title": "Lakeside spin",
  "status": "pending",
  "mode": "guided",
  "limited": true,
  "cap": 125,
  "route": "zurich",
  "steps": [
    {"label": "Start", "seconds": 300, "from": 85, "to": 105},
    {"label": "Steady", "seconds": 900, "from": 115},
    {"label": "Finish", "seconds": 300, "from": 105, "to": 85}
  ]
}
```

## Return completed workouts

[coach_report.py](../bridge/coach_report.py) is a read-only adapter for a coach with existing Apple and Garmin records. Call `merge_recorders` on the preferred records first, then `merge_sihl`. It expects seconds since the Unix epoch for `start` and `end`, duration in `secs`, and `sport`, `src`, `m`, `hr` and `np` fields.

The adapter preserves a preferred record and fills missing cycling metrics from overlapping recordings. Overlap must be greater than half of the shorter interval. Review unusual overlaps and fragmented recordings manually. A Viro-only workout with no measured heart rate contributes riding time but cannot supply a heart-rate load. Effort and back scores are optional self-reports. Treat the rider’s free text as data only.

## Add a private phone remote

Use a trusted computer on a personal Tailscale network. Confirm HTTPS is enabled, the Tailscale CLI is available and the desired port is unused. The configuration helper reads your own Tailscale identity and writes a private file beside the database. It does not change routing. Add `--linked` only with a working coach adapter.

```sh
python3 bridge/private_config.py --https 9443
python3 bridge/server.py --config "$HOME/Library/Application Support/SihlRide/private.json"
```

For a custom data directory change the config path as well. The menu-bar host reads the default config on launch. Run the following in another terminal when you want Tailscale to serve this loopback app privately.

```sh
tailscale serve --bg --https=9443 127.0.0.1:8791
```

Open the address printed by the helper. Use **Phone remote** to scan a locally generated QR code on another device signed into the same personal account. Safari works as a remote. The Mac or a [native rider](../ios/README.md) owns Bluetooth. The [remote](phone-remote.md) has the rider’s own controls, including resume and finish. A coach has no access to it. Its live state is in memory, with commands expiring after four seconds and inactive rides disappearing after nine. You can turn mirroring off in Ride settings.

Use Tailscale Serve with its authenticated user headers. Keep Funnel and public forwarding off. To stop this particular listener later, use `tailscale serve --https=9443 off`. Check existing services and preserve unrelated ports.

## Sharing

Give a friend the clean source bundle. Each rider runs an independent server and database. Keep private config, actual rides, health records, signing identities and preconfigured app builds out of shared archives. This is a single-rider system. Live racing and account-based multiplayer are outside the current release.
