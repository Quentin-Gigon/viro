# Send to Strava

You never need this to use Strava. Every ride can be downloaded as a FIT file and uploaded by hand at [strava.com/upload/select](https://www.strava.com/upload/select). This page sets up the optional **Send to Strava** button, which uploads straight from the ride summary.

It takes about ten minutes and some comfort with editing a text file.

## What it does

**Send to Strava** appears on the ride summary once your Viro server has a Strava API app. It uploads the FIT file named “Viro: {course}” and marks it as a Virtual Ride. If Strava refuses that update, the summary tells you.

The first time, a small window opens for Strava’s sign-in. The sign-in key stays in that browser. The server only holds your Strava app’s client secret and swaps sign-in codes for keys at `/api/strava/config`, `/api/strava/start` and `/api/strava/token`. It keeps no rider data. With no keys, those routes report “not configured” and the button stays hidden.

## Set it up

1. Go to [strava.com/settings/api](https://www.strava.com/settings/api) and create an API application. For **Authorization Callback Domain**, enter `localhost`. If you also open Viro through Tailscale (see [phone remote](phone-remote.md)), enter your computer’s Tailscale name without the port instead, for example `your-computer.your-tailnet.ts.net`. Strava always allows `localhost` as well. Viro sends you back to `http://localhost:8791/strava.html` or `https://<tailscale name>:<port>/strava.html`, depending on the address you opened Viro at.
2. Create or edit Viro’s private settings file. On a Mac it is `~/Library/Application Support/SihlRide/private.json` (or `$SIHL_HOME/private.json` if you set `SIHL_HOME`). Add a `strava` section with the **Client ID** and **Client Secret** from the Strava API page. A minimal file looks like this:

   ```json
   {
     "strava": { "client_id": "12345", "client_secret": "<40-character secret from the Strava API page>" }
   }
   ```

   If the file already has other keys (`domain`, `owner`, `linked`, `defaults`), keep them. Keep the file private: in Terminal, `chmod 600` it. `bridge/private_config.py` keeps this section when it rewrites the file.
3. Restart Viro. **Start Viro.command** and the menu-bar app pass this file to the server with `--config`. When started from a terminal, the server prints “Strava uploads are set up.”

## Privacy

Nothing is sent to Strava until you press **Send to Strava**. Rides on the Swiss courses include the public course map by default, so Strava can draw the route. Turn that off in **Ride settings → Add the Swiss course map to ride files and Strava**.
