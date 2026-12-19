// Send a finished ride to Strava as a FIT file. The Viro server keeps the Strava app's secret and
// only swaps sign-in codes for keys (/api/strava/*). The rider's keys stay in this browser, and the
// ride goes from this browser straight to Strava. Nothing here runs until the rider presses the button.
import { buildFit, rideName, rideDescription } from './export.mjs';

const KEY = 'viro-strava',
  API = 'https://www.strava.com/api/v3';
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

/** The Strava activity this browser already sent the ride to, if any. */
export const sentActivity = (rideId) => (read(KEY + '-sent') || {})[rideId] || null;
const remember = (rideId, activity) => {
  const sent = Object.entries(read(KEY + '-sent') || {}).slice(-199);
  write(KEY + '-sent', Object.fromEntries([...sent, [rideId, activity]]));
};
export const activityUrl = (id) => 'https://www.strava.com/activities/' + id;

// Sign in: open Strava's page in a small window and wait for strava.html to leave the key behind.
// Must be called straight from the click, before any await, or the browser blocks the window.
function connect() {
  const state = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => (n % 36).toString(36)).join('');
  if (!write(KEY + '-state', state) || !write(KEY + '-result', null))
    return Promise.reject(new Error('This browser is blocking storage, so Viro cannot remember your Strava sign-in.'));
  const w = window.open('/api/strava/start?state=' + state, 'viro-strava', 'width=520,height=760');
  if (!w) return Promise.reject(new Error('Your browser blocked the Strava window. Allow pop-ups for Viro and try again.'));
  return new Promise((done, fail) => {
    const t0 = Date.now(),
      tick = setInterval(() => {
        const res = read(KEY + '-result');
        if (res) {
          clearInterval(tick);
          write(KEY + '-result', null);
          if (res.ok) return done(read(KEY));
          return fail(
            new Error(
              res.why === 'not_set_up'
                ? 'Strava is not set up on this Viro server.'
                : res.why === 'scope'
                  ? 'Strava needs permission to upload activities. Try again and leave that box ticked.'
                  : 'Strava was not connected.',
            ),
          );
        }
        if (w.closed || Date.now() - t0 > 300000) {
          clearInterval(tick);
          fail(new Error('Strava was not connected.'));
        }
      }, 400);
  });
}

// A key good for at least the next minute: the saved one, a renewed one, or a new sign-in.
async function access() {
  let k = read(KEY);
  if (!k?.access) return (await connect()).access;
  if (k.until * 1000 > Date.now() + 60000) return k.access;
  const r = await fetch('/api/strava/token', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ refresh: k.refresh }),
  }).catch(() => null);
  const j = r && (await r.json().catch(() => null));
  if (j?.ok) {
    write(KEY, { access: j.access, refresh: j.refresh, until: j.until, name: k.name });
    return j.access;
  }
  if (!j || j.error === 'unreachable') throw new Error('Could not reach Strava. Try again in a moment.');
  write(KEY, null);
  throw new Error('Strava has forgotten this sign-in. Press Send to Strava again to sign in.');
}

export const forgetStrava = () => write(KEY, null);

const fileName = (ride) =>
  'viro-' + new Date(ride.startedAt).toISOString().replace(/[-:]|\.\d+/g, '') + '.fit';

/**
 * Upload the ride's FIT file. say(text, activityId) reports progress; returns the activity id or null.
 * The FIT says cycling / virtual activity, so Strava files it as a Virtual Ride by itself; the
 * sport_type update afterwards makes sure, and a refusal there is reported rather than hidden.
 */
export async function sendToStrava(ride, course, say) {
  const signedIn = !!read(KEY)?.access;
  const key = access(); // opens the sign-in window synchronously when needed
  say(signedIn ? 'Sending to Strava…' : 'Sign in to Strava in the window that just opened.');
  const token = await key;
  say('Sending to Strava…');
  const form = new FormData();
  form.append('file', new Blob([buildFit(ride, { course })], { type: 'application/octet-stream' }), fileName(ride));
  form.append('data_type', 'fit');
  form.append('trainer', '1');
  form.append('external_id', fileName(ride));
  form.append('name', rideName(ride));
  form.append('description', rideDescription(ride));
  const auth = { Authorization: 'Bearer ' + token };
  const r = await fetch(API + '/uploads', { method: 'POST', headers: auth, body: form }).catch(() => null);
  if (!r) throw new Error('Could not reach Strava. Try again in a moment, or download the FIT file.');
  if (r.status === 401) {
    write(KEY, null);
    throw new Error('Strava has forgotten this sign-in. Press Send to Strava again to sign in.');
  }
  let up = await r.json().catch(() => ({}));
  if (!r.ok && !up.error)
    throw new Error(
      r.status === 429
        ? 'Strava is busy (too many uploads just now). Try again in fifteen minutes.'
        : 'Strava did not take the ride (' + r.status + ').',
    );
  // Strava reads the file in its own time. Ask every two seconds until it is ready or says what was wrong.
  for (let i = 0; i < 30 && !up.error && !up.activity_id && up.id_str; i++) {
    await wait(2000);
    up = await fetch(API + '/uploads/' + up.id_str, { headers: auth })
      .then((x) => (x.ok ? x.json() : up))
      .catch(() => up);
  }
  if (up.error) {
    const dup = /duplicate of (?:.*?activities\/|activity )(\d+)/.exec(up.error);
    if (dup) {
      remember(ride.id, dup[1]);
      say('This ride is already on Strava.', dup[1]);
      return dup[1];
    }
    throw new Error('Strava said: ' + String(up.error).replace(/<[^>]*>/g, ''));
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
    body: new URLSearchParams({ sport_type: 'VirtualRide', trainer: 'true' }),
  }).catch(() => null);
  if (!put || !put.ok)
    say(
      'Your ride is on Strava, but Strava did not confirm it as a Virtual Ride (' +
        (put ? put.status : 'no answer') +
        '). Check the sport on Strava.',
      id,
    );
  else say('Your ride is on Strava as a Virtual Ride.', id);
  return id;
}
