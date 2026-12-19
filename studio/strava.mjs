// Send a finished ride to Strava as a FIT file. The Viro server keeps the Strava app's secret and
// only swaps sign-in codes for keys (/api/strava/*). The rider's keys stay in this browser, and the
// ride goes from this browser straight to Strava (Strava's API allows that from any page).
// Nothing here runs until the rider presses a button, and nothing here stands between the rider
// and the FIT file: every failure says what to do next, and Download FIT stays on the same screen.
import { buildFit, hasPositions, rideName, rideDescription } from './export.mjs';

const KEY = 'viro-strava',
  API = 'https://www.strava.com/api/v3',
  UPLOAD = 'activity:write';
export const UPLOAD_PAGE = 'https://www.strava.com/upload/select';
export const APPS_PAGE = 'https://www.strava.com/settings/apps';
const read = (k) => {
  try {
    return JSON.parse(localStorage.getItem(k));
  } catch {
    return null;
  }
};
const write = (k, v) => {
  try {
    if (v == null) localStorage.removeItem(k);
    else localStorage.setItem(k, JSON.stringify(v));
    return true;
  } catch {
    return false;
  }
};
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/** A refusal the rider can act on. next is 'connect' (sign in again), 'retry' (same again later) or 'file' (upload the FIT by hand). */
export class StravaError extends Error {
  constructor(message, next = 'file', status = 0) {
    super(message);
    this.next = next;
    this.status = status;
  }
}

export const strava = { ready: false };

/** Ask the server once whether a Strava app is configured. The button stays hidden otherwise. */
export async function stravaReady() {
  try {
    const r = await fetch('/api/strava/config');
    strava.ready = r.ok && !!(await r.json()).ready;
  } catch {
    strava.ready = false;
  }
  return strava.ready;
}

// Sign-ins saved before Viro recorded the granted scopes were only kept when they included uploads.
const scopes = (k) => (typeof k?.scope === 'string' ? k.scope.split(/[ ,]+/) : [UPLOAD]);
/** This browser's Strava sign-in: null, or { name, canUpload }. */
export function stravaAccount() {
  const k = read(KEY);
  return k?.access ? { name: k.name || '', canUpload: scopes(k).includes(UPLOAD) } : null;
}

/** The Strava activity this browser already sent the ride to, if any. */
export const sentActivity = (rideId) => (read(KEY + '-sent') || {})[rideId] || null;
const remember = (rideId, activity) => {
  const sent = Object.entries(read(KEY + '-sent') || {}).slice(-199);
  write(KEY + '-sent', Object.fromEntries([...sent, [rideId, activity]]));
};
export const activityUrl = (id) => 'https://www.strava.com/activities/' + id;

/** Strava's own words from an error body ({message, errors:[{resource, field, code}]} or an upload's error), without markup. */
export function stravaSaid(body) {
  if (!body || typeof body !== 'object') return '';
  const text = (x) => (typeof x === 'string' ? x.replace(/<[^>]*>/g, '').trim() : '');
  const parts = [text(body.error), text(body.message)];
  if (Array.isArray(body.errors))
    for (const e of body.errors.slice(0, 3))
      if (e && typeof e === 'object') parts.push([e.resource, e.field, e.code].map(text).filter(Boolean).join(' '));
  return [...new Set(parts.filter(Boolean))].join(' · ').slice(0, 240);
}
const quoted = (said) => (said ? ' Strava said: “' + said + '”.' : '');
// "AccessToken activity:write_permission missing" and the like: the sign-in lacks a permission.
const noPermission = (said) => /permission|scope/i.test(said);
// Strava names the activity a duplicate points to, sometimes inside a link: read it before the markup goes.
const duplicateOf = (body) => {
  const raw = [body?.error, body?.message, ...(Array.isArray(body?.errors) ? body.errors.map((e) => e?.code) : [])]
    .filter((x) => typeof x === 'string')
    .join(' ');
  if (!/duplicate/i.test(raw)) return null;
  return { id: (/duplicate of (?:.*?activities\/|activity )(\d+)/.exec(raw) || [])[1] || null };
};

/** Tell Viro's server log what Strava refused, so a failure can be diagnosed later. No keys, no ride data. */
function report(stage, status, body) {
  const errors = Array.isArray(body?.errors)
    ? body.errors.slice(0, 3).map((e) => ({ resource: e?.resource, field: e?.field, code: e?.code }))
    : [];
  fetch('/api/strava/report', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ stage, status, message: body?.message ?? body?.error ?? '', errors }),
  }).catch(() => {});
}

/** Turn Strava's answer into the rider's words and the next step. */
export function explain(status, body) {
  const said = stravaSaid(body);
  if ((status === 401 || status === 403) && noPermission(said))
    return new StravaError(
      'Strava has not given Viro permission to upload your rides. Connect Strava again and leave “Upload your activities” ticked.' +
        quoted(said),
      'connect',
      status,
    );
  if (status === 401)
    return new StravaError('Strava has signed Viro out. Connect Strava again, then send the ride.' + quoted(said), 'connect', status);
  if (status === 403)
    return new StravaError(
      'Strava refused the upload (403).' +
        quoted(said) +
        ' Connect Strava again with the Strava account that owns your Viro API app, and leave “Upload your activities” ticked. Or download the FIT file and upload it on strava.com.',
      'connect',
      status,
    );
  if (status === 429)
    return new StravaError('Strava is busy (too many uploads just now). Try again in fifteen minutes.' + quoted(said), 'retry', status);
  if (!status || status >= 500)
    return new StravaError(
      'Strava is having trouble just now' + (status ? ' (' + status + ')' : '') + '. Try again in a few minutes.' + quoted(said),
      'retry',
      status,
    );
  return new StravaError(
    'Strava could not take this ride (' + status + ').' + quoted(said) + ' Download the FIT file and upload it on strava.com.',
    'file',
    status,
  );
}

// Sign in: open Strava's page in a small window and wait for strava.html to leave the key behind.
// Must be called straight from the click, before any await, or the browser blocks the window.
// again=true makes Strava show its permission page even if Viro was allowed before.
function connect(again = false) {
  const state = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => (n % 36).toString(36)).join('');
  if (!write(KEY + '-state', state) || !write(KEY + '-result', null))
    return Promise.reject(
      new StravaError('This browser is blocking storage, so Viro cannot remember your Strava sign-in. Download the FIT file instead.', 'file'),
    );
  const w = window.open('/api/strava/start?state=' + state + (again ? '&again=1' : ''), 'viro-strava', 'width=520,height=760');
  if (!w)
    return Promise.reject(new StravaError('Your browser blocked the Strava window. Allow pop-ups for Viro and try again.', 'connect'));
  return new Promise((done, fail) => {
    const t0 = Date.now(),
      tick = setInterval(() => {
        const res = read(KEY + '-result');
        if (res) {
          clearInterval(tick);
          write(KEY + '-result', null);
          if (res.ok) return done(read(KEY));
          return fail(
            res.why === 'not_set_up'
              ? new StravaError('Strava is not set up on this Viro server. Download the FIT file instead.', 'file')
              : res.why === 'scope'
                ? new StravaError(
                    'Strava did not give Viro permission to upload. Connect Strava again and leave “Upload your activities” ticked.',
                    'connect',
                  )
                : new StravaError('Strava was not connected.', 'connect'),
          );
        }
        if (w.closed || Date.now() - t0 > 300000) {
          clearInterval(tick);
          fail(new StravaError('Strava was not connected.', 'connect'));
        }
      }, 400);
  });
}

/** Settings: sign in to Strava (again). Call straight from the click. Resolves to stravaAccount(). */
export const connectStrava = () => connect(true).then(stravaAccount);

/** Settings: forget the sign-in here and ask Strava to revoke Viro's access. Returns whether Strava confirmed. */
export async function disconnectStrava() {
  const k = read(KEY);
  write(KEY, null);
  if (!k?.access) return false;
  const r = await fetch('https://www.strava.com/oauth/deauthorize', {
    method: 'POST',
    body: new URLSearchParams({ access_token: k.access }),
  }).catch(() => null);
  return !!r?.ok;
}

// A key good for at least the next minute: the saved one or a renewed one.
async function renewed(k) {
  if (k.until * 1000 > Date.now() + 60000) return k.access;
  const r = await fetch('/api/strava/token', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ refresh: k.refresh }),
  }).catch(() => null);
  const j = r && (await r.json().catch(() => null));
  if (j?.ok) {
    // Strava rotates the refresh token: the old one stops working now.
    write(KEY, { access: j.access, refresh: j.refresh, until: j.until, name: k.name, scope: j.scope || k.scope });
    return j.access;
  }
  if (!j || j.error === 'unreachable') throw new StravaError('Could not reach Strava. Try again in a moment.', 'retry');
  write(KEY, null);
  throw new StravaError('Strava has signed Viro out. Connect Strava again, then send the ride.', 'connect');
}

const fileName = (ride) => 'viro-' + new Date(ride.startedAt).toISOString().replace(/[-:]|\.\d+/g, '') + '.fit';

/**
 * Upload the ride's FIT file. say(text, activityId) reports progress; returns the activity id or null.
 * again=true signs in afresh first (the rider pressed "Connect Strava again").
 * Throws a StravaError whose message is for the rider and whose next says what to offer.
 * The FIT says cycling / virtual activity, so Strava files it as a Virtual Ride by itself; the
 * sport_type update afterwards makes sure, and a refusal there is reported rather than hidden.
 * A ride whose file carries course positions is never flagged as a trainer ride (Strava would drop its map).
 */
export async function sendToStrava(ride, course, say, { again = false } = {}) {
  const k = read(KEY),
    signIn = again || !k?.access || !scopes(k).includes(UPLOAD);
  // Opens the sign-in window synchronously when needed.
  const key = signIn ? connect(again || !!k?.access).then((x) => x.access) : renewed(k);
  say(signIn ? 'Sign in to Strava in the window that just opened.' : 'Sending to Strava…');
  const token = await key;
  say('Sending to Strava…');
  const form = new FormData();
  form.append('file', new Blob([buildFit(ride, { course })], { type: 'application/octet-stream' }), fileName(ride));
  form.append('data_type', 'fit');
  // Strava hides the map and elevation of a trainer-flagged ride. A file with course positions must not
  // carry the flag; one without has no map to lose, and Strava would mark it as a trainer ride anyway.
  const mapped = hasPositions(ride, course);
  if (!mapped) form.append('trainer', '1');
  form.append('external_id', fileName(ride));
  form.append('name', rideName(ride));
  form.append('description', rideDescription(ride));
  const auth = { Authorization: 'Bearer ' + token };
  const r = await fetch(API + '/uploads', { method: 'POST', headers: auth, body: form }).catch(() => null);
  if (!r) throw new StravaError('Could not reach Strava. Check the connection and try again, or download the FIT file.', 'retry');
  let up = await r.json().catch(() => ({}));
  if (!r.ok && typeof up?.error !== 'string') {
    const dup = duplicateOf(up);
    if (dup) return already(ride, dup.id, say);
    report('upload', r.status, up);
    const e = explain(r.status, up);
    if (r.status === 401 && e.next === 'connect' && !noPermission(stravaSaid(up))) write(KEY, null);
    throw e;
  }
  // Strava reads the file in its own time. Ask every two seconds until it is ready or says what was wrong.
  for (let i = 0; i < 30 && !up.error && !up.activity_id && up.id_str; i++) {
    await wait(2000);
    up = await fetch(API + '/uploads/' + up.id_str, { headers: auth })
      .then((x) => (x.ok ? x.json() : up))
      .catch(() => up);
  }
  if (up.error) {
    const said = stravaSaid({ error: up.error });
    const dup = duplicateOf(up);
    if (dup) return already(ride, dup.id, say);
    report('processing', r.status, { error: said });
    throw new StravaError(
      'Strava could not read this ride.' + quoted(said) + ' Download the FIT file and upload it on strava.com.',
      'file',
    );
  }
  if (!up.activity_id) {
    say('Sent. Strava is still reading it; it will be in your feed shortly.');
    return null;
  }
  const id = String(up.activity_id);
  remember(ride.id, id);
  const put = await fetch(API + '/activities/' + id, {
    method: 'PUT',
    headers: auth,
    // trainer is left out when the file has positions: not sending it changes nothing, so the map stays.
    body: new URLSearchParams(mapped ? { sport_type: 'VirtualRide' } : { sport_type: 'VirtualRide', trainer: 'true' }),
  }).catch(() => null);
  if (!put || !put.ok) {
    if (put) report('sport_type', put.status, await put.json().catch(() => ({})));
    say(
      'Your ride is on Strava, but Strava did not confirm it as a Virtual Ride (' +
        (put ? put.status : 'no answer') +
        '). Check the sport on Strava.',
      id,
    );
  } else say('Your ride is on Strava as a Virtual Ride.', id);
  return id;
}

function already(ride, id, say) {
  if (id) remember(ride.id, id);
  say('This ride is already on Strava.', id);
  return id;
}
