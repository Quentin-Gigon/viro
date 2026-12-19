// Strava sends the rider back to /strava.html after sign-in. Swap the one-time code for a key,
// leave the key in this browser for the waiting ride window, and close.
const KEY = 'viro-strava',
  q = new URLSearchParams(location.search),
  msg = document.getElementById('msg');
const say = (t) => (msg.textContent = t);
const fail = (t, why) => {
  try {
    localStorage.setItem(KEY + '-result', JSON.stringify({ ok: false, why, at: Date.now() }));
  } catch {}
  say(t);
};
history.replaceState(null, '', location.pathname); // keep the one-time code out of the address bar

async function finish() {
  let wanted = '';
  try {
    wanted = localStorage.getItem(KEY + '-state') || '';
    localStorage.removeItem(KEY + '-state');
  } catch {}
  wanted = wanted.replace(/"/g, '');
  if (q.get('error') === 'not_set_up') return fail('Strava is not set up on this Viro server.', 'not_set_up');
  if (q.get('error')) return fail('You did not connect Strava. You can close this window.', 'declined');
  if (!q.get('code') || !wanted || q.get('state') !== wanted)
    return fail('That did not work. Close this window and press Send to Strava again.', 'state');
  // Strava lets the rider untick permissions and reports what was granted in the scope parameter.
  const granted = (q.get('scope') || '').split(/[ ,]+/).filter(Boolean);
  if (!granted.includes('activity:write'))
    return fail(
      'Viro needs permission to upload your rides. Close this window, choose Connect Strava again and leave “Upload your activities” ticked.',
      'scope',
    );
  try {
    const r = await fetch('/api/strava/token', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ code: q.get('code') }),
    });
    const j = await r.json();
    if (!j.ok)
      return fail(
        j.error === 'not_set_up'
          ? 'Strava is not set up on this Viro server.'
          : 'Strava did not accept that. Close this window and try again.',
        j.error,
      );
    if (j.scope && !String(j.scope).split(/[ ,]+/).includes('activity:write'))
      return fail('Viro needs permission to upload your rides. Close this window, choose Connect Strava again and leave “Upload your activities” ticked.', 'scope');
    localStorage.setItem(
      KEY,
      JSON.stringify({ access: j.access, refresh: j.refresh, until: j.until, name: j.name, scope: j.scope || granted.join(',') }),
    );
    localStorage.setItem(KEY + '-result', JSON.stringify({ ok: true, at: Date.now() }));
    say('Connected. Sending your ride…');
    setTimeout(() => {
      window.close();
      say('Connected. You can close this window.');
    }, 600);
  } catch {
    fail('Could not reach Viro. Close this window and try again.', 'network');
  }
}
finish();
