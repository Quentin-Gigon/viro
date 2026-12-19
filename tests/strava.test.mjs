import test from 'node:test';
import assert from 'node:assert/strict';

// A browser just big enough for strava.mjs: storage, timers that do not wait, fetch and window.open.
const storage = new Map();
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: (k) => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: (k) => storage.delete(k),
} });
globalThis.setTimeout = (fn) => (queueMicrotask(fn), 0);
globalThis.window = { open: () => null };
let routes = [];
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url, ...init });
  if (url === '/api/strava/report') return { ok: true, status: 200, json: async () => ({ ok: true }) };
  const handler = routes.find(([match]) => url.includes(match));
  if (!handler) throw new Error('unexpected fetch ' + url);
  const [status, body] = handler[1](init);
  return { ok: status >= 200 && status < 300, status, json: async () => body };
};

const { sendToStrava, stravaReady, strava, sentActivity, stravaAccount, disconnectStrava, explain, stravaSaid, StravaError } = await import(
  '../studio/strava.mjs'
);

const startedAt = Date.parse('2026-12-19T07:00:00Z');
const ride = {
  id: 'ride-1', title: 'Endurance', courseName: 'Zürich Lakefront', startedAt, endedAt: startedAt + 3000,
  elapsed: 3, distance: 27, ascent: 0,
  samples: [1, 2, 3].map((t) => ({ t, at: startedAt + t * 1000, distance: 9 * t, speed: 9, altitude: 408, watts: 200, rpm: 88, hr: 130 })),
};
const course = { points: [[0, 408, 47.3662, 8.5408], [1000, 410, 47.3600, 8.5480]] };
const signIn = () => storage.set('viro-strava', JSON.stringify({ access: 'acc', refresh: 'ref', until: Date.now() / 1000 + 3600 }));

test('config decides whether the button shows', async () => {
  routes = [['/api/strava/config', () => [200, { ready: false }]]];
  assert.equal(await stravaReady(), false);
  routes = [['/api/strava/config', () => [200, { ready: true }]]];
  assert.equal(await stravaReady(), true);
  assert.equal(strava.ready, true);
});

test('uploads the FIT as a Viro virtual ride and reports a refused sport update', async () => {
  signIn();
  calls.length = 0;
  routes = [
    ['/uploads/77', () => [200, { id_str: '77', activity_id: 555, error: null }]],
    ['/uploads', () => [201, { id_str: '77', activity_id: null, error: null }]],
    ['/activities/555', () => [403, {}]],
  ];
  const said = [];
  const id = await sendToStrava(ride, course, (text, activity) => said.push([text, activity]));
  assert.equal(id, '555');
  const upload = calls.find((c) => c.method === 'POST');
  assert.equal(upload.headers.Authorization, 'Bearer acc');
  const form = upload.body;
  assert.equal(form.get('data_type'), 'fit');
  assert.equal(form.has('trainer'), false); // a course with positions: Strava would hide the map
  assert.equal(form.get('name'), 'Viro: Zürich Lakefront');
  assert.equal(form.get('description'), 'Ridden indoors on Viro · Endurance.');
  assert.equal(form.get('external_id'), 'viro-20261219T070000Z.fit');
  const file = new Uint8Array(await form.get('file').arrayBuffer());
  assert.equal(new TextDecoder().decode(file.subarray(8, 12)), '.FIT');
  const put = calls.find((c) => c.method === 'PUT');
  assert.equal(put.body.get('sport_type'), 'VirtualRide');
  assert.equal(put.body.has('trainer'), false);
  assert.deepEqual(said.at(-1), ['Your ride is on Strava, but Strava did not confirm it as a Virtual Ride (403). Check the sport on Strava.', '555']);
  assert.equal(sentActivity('ride-1'), '555');
});

test('a ride without course positions keeps the trainer flag, on the upload and the update', async () => {
  for (const noPositions of [null, undefined, { points: [[0, 0, 0, 0]] }]) {
    signIn();
    calls.length = 0;
    routes = [
      ['/uploads', () => [201, { id_str: '5', activity_id: 6, error: null }]],
      ['/activities/6', () => [200, {}]],
    ];
    await sendToStrava({ ...ride, id: 'ride-aurora' }, noPositions, () => {});
    assert.equal(calls.find((c) => c.method === 'POST').body.get('trainer'), '1');
    const put = calls.find((c) => c.method === 'PUT').body;
    assert.equal(put.get('sport_type'), 'VirtualRide');
    assert.equal(put.get('trainer'), 'true');
  }
});

test('the trainer flag follows the same decision as the positions in the FIT', async () => {
  const { buildFit, hasPositions } = await import('../studio/export.mjs');
  for (const c of [course, null, { points: [[0, 0, 0, 0]] }]) {
    signIn();
    calls.length = 0;
    routes = [['/uploads', () => [201, { id_str: '5', activity_id: 6, error: null }]], ['/activities/6', () => [200, {}]]];
    await sendToStrava({ ...ride, id: 'ride-agree' }, c, () => {});
    const flagged = calls.find((c) => c.method === 'POST').body.get('trainer') === '1';
    assert.equal(flagged, !hasPositions(ride, c));
    assert.equal(buildFit(ride, { course: c }).length > buildFit(ride).length, hasPositions(ride, c));
  }
});

test('a confirmed sport update, a duplicate and a forgotten sign-in', async () => {
  signIn();
  routes = [
    ['/uploads', () => [201, { id_str: '8', activity_id: 9, error: null }]],
    ['/activities/9', () => [200, {}]],
  ];
  const said = [];
  await sendToStrava({ ...ride, id: 'ride-2' }, null, (t) => said.push(t));
  assert.equal(said.at(-1), 'Your ride is on Strava as a Virtual Ride.');

  routes = [['/uploads', () => [400, { id_str: '8', error: 'viro.fit duplicate of activity 4242' }]]];
  assert.equal(await sendToStrava({ ...ride, id: 'ride-3' }, null, () => {}), '4242');
  assert.equal(sentActivity('ride-3'), '4242');

  routes = [['/uploads', () => [401, { message: 'Authorization Error', errors: [{ resource: 'Athlete', field: 'access_token', code: 'invalid' }] }]]];
  await assert.rejects(sendToStrava(ride, null, () => {}), (e) => e instanceof StravaError && e.next === 'connect' && /signed Viro out/.test(e.message));
  assert.equal(localStorage.getItem('viro-strava'), null);
});

test('without a sign-in it opens Strava, and says so when the window is blocked', async () => {
  storage.clear();
  let opened = null;
  window.open = (url) => ((opened = url), null);
  await assert.rejects(sendToStrava(ride, null, () => {}), /blocked the Strava window/);
  assert.match(opened, /^\/api\/strava\/start\?state=[a-z0-9]{16}$/);
});

const reports = () => calls.filter((c) => c.url === '/api/strava/report').map((c) => JSON.parse(c.body));

test('a 403 shows Strava’s own words, offers to connect again, keeps the key and tells the server log', async () => {
  signIn();
  calls.length = 0;
  const body = { message: 'Forbidden', errors: [{ resource: 'Application', field: 'athletes', code: 'limit exceeded' }] };
  routes = [['/uploads', () => [403, body]]];
  await assert.rejects(sendToStrava({ ...ride, id: 'ride-403' }, null, () => {}), (e) => {
    assert.equal(e.next, 'connect');
    assert.equal(e.status, 403);
    assert.match(e.message, /^Strava refused the upload \(403\)\. Strava said: “Forbidden · Application athletes limit exceeded”\./);
    assert.match(e.message, /download the FIT file/);
    return true;
  });
  assert.deepEqual(reports(), [{ stage: 'upload', status: 403, message: 'Forbidden', errors: body.errors }]);
  assert.ok(!reports()[0].token && !JSON.stringify(reports()).includes('acc'));
  assert.equal(JSON.parse(localStorage.getItem('viro-strava')).access, 'acc');
  assert.equal(sentActivity('ride-403'), null);
});

test('a missing upload permission says so in plain words, whatever the status', async () => {
  for (const status of [401, 403]) {
    signIn();
    routes = [['/uploads', () => [status, { message: 'Authorization Error', errors: [{ resource: 'AccessToken', field: 'activity:write_permission', code: 'missing' }] }]]];
    await assert.rejects(sendToStrava(ride, null, () => {}), (e) =>
      e.next === 'connect' && /not given Viro permission to upload/.test(e.message) && /Upload your activities/.test(e.message));
    assert.ok(localStorage.getItem('viro-strava'), 'keeps the sign-in so the name still shows');
  }
});

test('busy, broken and unreadable answers each offer the right next step', () => {
  assert.equal(explain(429, {}).next, 'retry');
  assert.equal(explain(502, {}).next, 'retry');
  assert.equal(explain(0, null).next, 'retry');
  const bad = explain(400, { message: 'Bad Request', errors: [{ resource: 'Upload', field: 'data_type', code: 'invalid' }] });
  assert.equal(bad.next, 'file');
  assert.match(bad.message, /Strava said: “Bad Request · Upload data_type invalid”/);
  assert.equal(stravaSaid({ error: 'x.fit <a href="/activities/5">duplicate</a>' }), 'x.fit duplicate');
  assert.equal(stravaSaid('nope'), '');
});

test('unreachable Strava and a file Strava cannot read', async () => {
  signIn();
  routes = [['/uploads', () => { throw new Error('offline'); }]];
  await assert.rejects(sendToStrava(ride, null, () => {}), (e) => e.next === 'retry' && /Could not reach Strava/.test(e.message));
  calls.length = 0;
  routes = [
    ['/uploads/31', () => [200, { id_str: '31', error: 'Improperly formatted data.', activity_id: null }]],
    ['/uploads', () => [201, { id_str: '31', error: null, activity_id: null }]],
  ];
  await assert.rejects(sendToStrava(ride, null, () => {}), (e) => e.next === 'file' && /Improperly formatted data/.test(e.message));
  assert.equal(reports()[0].stage, 'processing');
});

test('a ride already on Strava is a success, from the first answer or after processing', async () => {
  signIn();
  routes = [
    ['/uploads/40', () => [200, { id_str: '40', error: "viro.fit duplicate of <a href='/activities/9876'>Morning Ride</a>", activity_id: null }]],
    ['/uploads', () => [201, { id_str: '40', error: null, activity_id: null }]],
  ];
  const said = [];
  assert.equal(await sendToStrava({ ...ride, id: 'ride-dup' }, null, (t, a) => said.push([t, a])), '9876');
  assert.deepEqual(said.at(-1), ['This ride is already on Strava.', '9876']);
  assert.equal(sentActivity('ride-dup'), '9876');
  routes = [['/uploads', () => [409, { message: 'Conflict', errors: [{ resource: 'Upload', field: 'file', code: 'duplicate of activity 1234' }] }]]];
  assert.equal(await sendToStrava({ ...ride, id: 'ride-dup2' }, null, () => {}), '1234');
});

test('a sign-in without upload permission, or Connect Strava again, opens Strava’s permission page', async () => {
  storage.set('viro-strava', JSON.stringify({ access: 'acc', refresh: 'ref', until: Date.now() / 1000 + 3600, name: 'Q', scope: 'read' }));
  assert.deepEqual(stravaAccount(), { name: 'Q', canUpload: false });
  let opened = null;
  window.open = (url) => ((opened = url), null);
  await assert.rejects(sendToStrava(ride, null, () => {}), (e) => e.next === 'connect' && /blocked the Strava window/.test(e.message));
  assert.match(opened, /^\/api\/strava\/start\?state=[a-z0-9]{16}&again=1$/);
  signIn();
  assert.deepEqual(stravaAccount(), { name: '', canUpload: true }, 'sign-ins saved before scopes were recorded passed the upload check');
  await assert.rejects(sendToStrava(ride, null, () => {}, { again: true }));
  assert.match(opened, /&again=1$/);
});

test('an expired key is renewed through Viro, keeping the name and scopes, and a refused renewal asks to connect again', async () => {
  storage.set('viro-strava', JSON.stringify({ access: 'old', refresh: 'ref1', until: 1, name: 'Q', scope: 'read,activity:write' }));
  calls.length = 0;
  routes = [
    ['/api/strava/token', () => [200, { ok: true, access: 'new', refresh: 'ref2', until: Date.now() / 1000 + 21600 }]],
    ['/uploads', () => [201, { id_str: '50', activity_id: 51, error: null }]],
    ['/activities/51', () => [200, {}]],
  ];
  await sendToStrava({ ...ride, id: 'ride-renew' }, null, () => {});
  assert.deepEqual(JSON.parse(calls[0].body), { refresh: 'ref1' });
  assert.equal(calls.find((c) => c.method === 'POST' && c.url.endsWith('/uploads')).headers.Authorization, 'Bearer new');
  const saved = JSON.parse(localStorage.getItem('viro-strava'));
  assert.deepEqual([saved.refresh, saved.name, saved.scope], ['ref2', 'Q', 'read,activity:write']);
  storage.set('viro-strava', JSON.stringify({ access: 'old', refresh: 'ref1', until: 1 }));
  routes = [['/api/strava/token', () => [200, { ok: false, error: 'refused' }]]];
  await assert.rejects(sendToStrava(ride, null, () => {}), (e) => e.next === 'connect');
  assert.equal(localStorage.getItem('viro-strava'), null);
});

test('disconnect forgets the key here and asks Strava to revoke it', async () => {
  signIn();
  calls.length = 0;
  routes = [['/oauth/deauthorize', () => [200, {}]]];
  assert.equal(await disconnectStrava(), true);
  assert.equal(calls[0].body.get('access_token'), 'acc');
  assert.equal(stravaAccount(), null);
  assert.equal(sentActivity('ride-dup'), '9876', 'rides already sent stay marked');
  assert.equal(await disconnectStrava(), false);
});
