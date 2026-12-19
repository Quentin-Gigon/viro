# Send to Strava

You never need this to use Strava. Every ride can be downloaded as a FIT file and uploaded by hand at [strava.com/upload/select](https://www.strava.com/upload/select). This page sets up the optional **Send to Strava** button, which uploads straight from the ride summary.

It takes about ten minutes and some comfort with editing a text file.

## What it does

**Send to Strava** appears on the ride summary once your Viro server has a Strava API app, and on saved rides opened from **History**, so you can send a ride later or try again without riding again. It uploads the FIT file named “Viro: {course}” and marks it as a Virtual Ride.

The first time, a small window opens for Strava’s sign-in. Leave **Upload your activities** ticked: Viro cannot upload without it. Strava also asks to **View data about your private activities**. That one is optional: it lets Viro mark the upload as a Virtual Ride when your Strava activities are private by default. The sign-in key stays in that browser. The server only holds your Strava app’s client secret and swaps sign-in codes for keys at `/api/strava/config`, `/api/strava/start` and `/api/strava/token`. It keeps no rider data. With no keys, those routes report “not configured” and the button stays hidden.

## Set it up

Use the Strava account that will receive the rides. A new Strava API app accepts only the account that created it.

1. Go to [strava.com/settings/api](https://www.strava.com/settings/api) and create an API application. For **Authorization Callback Domain**, enter `localhost`. If you also open Viro through Tailscale (see [phone remote](phone-remote.md)), enter your computer’s Tailscale name without the port instead, for example `your-computer.your-tailnet.ts.net`. Strava always allows `localhost` as well. Viro sends you back to `http://localhost:8791/strava.html` or `https://<tailscale name>:<port>/strava.html`, depending on the address you opened Viro at.
2. Create or edit Viro’s private settings file. On a Mac it is `~/Library/Application Support/SihlRide/private.json` (or `$SIHL_HOME/private.json` if you set `SIHL_HOME`). Add a `strava` section with the **Client ID** and **Client Secret** from the Strava API page. A minimal file looks like this:

   ```json
   {
     "strava": { "client_id": "12345", "client_secret": "<40-character secret from the Strava API page>" }
   }
   ```

   If the file already has other keys (`domain`, `owner`, `linked`, `defaults`), keep them. Keep the file private: in Terminal, `chmod 600` it. `bridge/private_config.py` keeps this section when it rewrites the file.
3. Restart Viro. **Start Viro.command** and the menu-bar app pass this file to the server with `--config`. When started from a terminal, the server prints “Strava uploads are set up.”

## If Strava refuses a ride

The summary shows what went wrong in plain words, followed by Strava’s own message, and offers the next step: **Connect Strava again**, **Try again**, or download the FIT file and upload it on strava.com. **Download FIT** stays on screen in every case. A ride Strava already has counts as sent, with a link to it. Refusals are also written to the server log (`server.log` in Viro’s data folder), without keys or ride data. [When Strava says no](#when-strava-says-no) lists each case.

## Connect again or disconnect

**Ride settings** shows which Strava account is connected. **Connect again** opens Strava’s permission page, even if you allowed Viro before. **Disconnect Strava** forgets the key in this browser and asks Strava to revoke Viro’s access. If Strava cannot be reached, the key is still forgotten here and settings point to Strava’s **My Apps** page. Rides already sent stay marked as sent.

## Privacy

Nothing is sent to Strava until you press **Send to Strava**. Rides on the Swiss courses include the public course map by default, so Strava can draw the route. Turn that off in **Ride settings → Add the Swiss course map to ride files and Strava**.

## How Send to Strava works

The technical detail behind the sections above.

### Who holds what

- The Viro server holds only the Strava API app's client id and secret (private config, `strava` section). It sends the rider to Strava's sign-in (`/api/strava/start`) and swaps a sign-in code or refresh token for a key (`/api/strava/token`). It keeps no keys and no rider data.
- The browser keeps the rider's key in `localStorage` (`viro-strava`: access, refresh, expiry, first name, granted scopes), and the ids of rides it has sent (`viro-strava-sent`).
- The ride goes from the browser straight to Strava. Strava's API answers cross-origin requests from any page (`Access-Control-Allow-Origin: *`, `Authorization` allowed) for `POST /uploads`, `GET /uploads/{id}`, `PUT /activities/{id}` and `POST /oauth/deauthorize`. This was checked with preflight requests on 19 Dec 2026.

### Permissions

Viro asks for `read,activity:write,activity:read_all`:

| Scope | Strava's box | Why |
| --- | --- | --- |
| `activity:write` | Upload your activities | Required. Without it Viro cannot upload. |
| `activity:read_all` | View data about your private activities | Optional. Lets Viro mark an upload as a Virtual Ride when your activities are private ("Only You") by default. |
| `read` | Public profile | Strava shows it as always granted. |

Strava lets the rider untick boxes and reports what was granted in the `scope` parameter on the way back to `/strava.html`. Viro checks it there and again in the token response. If `activity:write` is missing, it keeps no key and says so in plain words, with **Connect Strava again**. Pressing that, or **Connect again** in settings, opens Strava's permission page even if Viro was allowed before (`approval_prompt=force`).

### Sending

1. If this browser has no key, or a key without upload permission, the sign-in window opens first. It must open straight from the click, so nothing awaits before it.
2. A key that expires within a minute is renewed through `/api/strava/token`. Strava rotates the refresh token on renewal; Viro saves the new one at once.
3. `POST https://www.strava.com/api/v3/uploads` with `Authorization: Bearer <key>` and multipart fields `file` (`viro-YYYYMMDDTHHMMSSZ.fit`), `data_type=fit`, `external_id` (the same file name), `name` ("Viro: {course}") and `description`. `trainer=1` is added only when the file has no course positions (see below).
4. Viro asks `GET /uploads/{id_str}` every two seconds, up to a minute, until Strava gives an `activity_id` or an `error`.
5. `PUT /activities/{id}` with `sport_type=VirtualRide`, and `trainer=true` only when the file has no course positions. The FIT file already says cycling / virtual activity, so a refusal here leaves a Virtual Ride on Strava in practice. The summary says so rather than hiding it.

**The trainer flag and the map.** Strava hides the map and elevation of an activity flagged as a trainer ride (its "Indoor Cycling" tag). Whether the file carries positions is decided by `hasPositions` in `studio/export.mjs`, the same check `buildFit` uses: a surveyed course (such as Furka) has them, the fictional Aurora route and a ride with positions switched off do not. A ride with positions is sent without `trainer`, on the upload and on the update, so it shows as a Virtual Ride with its map. A ride without positions has no map to lose, so it keeps `trainer=1`. Strava's upload reference says files without lat/lng are marked stationary automatically and `trainer=1` forces it, so omitting the flag on an upload with positions leaves it unset. Its update reference does not say what an omitted `trainer` does; Viro relies on the usual rule for an optional field of a PUT, that it stays as it is. Checked by hand on 19 Dec 2026: the same Furka FIT uploaded on strava.com with the Indoor Cycling tag showed no map; without it, a Virtual Ride with the map and 327 m. Real Strava has not been exercised through Send to Strava itself.

A saved ride can be sent at any time from **History**: open the ride and press **Send to Strava**. A failed upload can be retried the same way, without riding again.

### When Strava says no

Every refusal is shown in the rider's words, followed by Strava's own message, for example: *Strava refused the upload (403). Strava said: "Forbidden · Application athletes limit exceeded".* **Download FIT** stays on the same screen in every case, and a link to Strava's upload page is offered.

| Strava's answer | Viro says | Next step offered |
| --- | --- | --- |
| 401 or 403 naming a missing permission | Strava has not given Viro permission to upload | Connect Strava again |
| 401 otherwise | Strava has signed Viro out (the key is forgotten) | Connect Strava again |
| 403 otherwise | Strava refused the upload, in Strava's words | Connect Strava again with the account that owns the API app, or upload the FIT by hand |
| 429 | Strava is busy | Try again in fifteen minutes |
| 5xx or no answer | Strava is having trouble | Try again (the button reads **Try again**) |
| Other 4xx, or a processing error | Strava could not read this ride | Download FIT and upload it on strava.com |
| "duplicate of activity N" | This ride is already on Strava, with a link | Nothing: this counts as sent |

Each refusal also posts a single line to `/api/strava/report`, which the server prints to its log (`~/Library/Application Support/SihlRide/server.log`), for example `Strava refused upload: status 403 message 'Forbidden' errors [Application/athletes/limit exceeded]`. It carries the stage, the status and Strava's message and error codes: no key, no ride data.

### The 403 on 19 Dec 2026

The first real upload was refused with a bare "Strava did not take the ride (403)". The Viro version of the day did not show or record Strava's error body, so the exact reason was lost. What was established:

- Not CORS and not Strava's edge firewall: the same request with an invalid key gets Strava's normal JSON 401 with CORS headers, so a 403 the page could read came from Strava's API judging a real key.
- Viro had requested `activity:write`, and the return page refused any sign-in whose `scope` lacked it, so a plainly unticked upload box is unlikely. Viro now also catches any refusal that names a missing permission.
- Strava's documentation does not list 403 for uploads at all. New API apps have an athlete capacity of 1 ("Single Player Mode"): only the account that created the app can use it, though the docs do not say what another account gets. That, or a restriction on the API app or account, fits the facts but is not proven.

The next refusal will show Strava's words on screen and in the server log.
