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
  const handler = routes.find(([match]) => url.includes(match));
  if (!handler) throw new Error('unexpected fetch ' + url);
  const [status, body] = handler[1](init);
  return { ok: status >= 200 && status < 300, status, json: async () => body };
};

const { sendToStrava, stravaReady, strava, sentActivity } = await import('../studio/strava.mjs');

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
  assert.equal(form.get('trainer'), '1');
  assert.equal(form.get('name'), 'Viro: Zürich Lakefront');
  assert.equal(form.get('description'), 'Ridden indoors on Viro · Endurance.');
  assert.equal(form.get('external_id'), 'viro-20261219T070000Z.fit');
  const file = new Uint8Array(await form.get('file').arrayBuffer());
  assert.equal(new TextDecoder().decode(file.subarray(8, 12)), '.FIT');
  const put = calls.find((c) => c.method === 'PUT');
  assert.equal(put.body.get('sport_type'), 'VirtualRide');
  assert.deepEqual(said.at(-1), ['Your ride is on Strava, but Strava did not confirm it as a Virtual Ride (403). Check the sport on Strava.', '555']);
  assert.equal(sentActivity('ride-1'), '555');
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

  routes = [['/uploads', () => [401, {}]]];
  await assert.rejects(sendToStrava(ride, null, () => {}), /forgotten this sign-in/);
  assert.equal(localStorage.getItem('viro-strava'), null);
});

test('without a sign-in it opens Strava, and says so when the window is blocked', async () => {
  storage.clear();
  let opened = null;
  window.open = (url) => ((opened = url), null);
  await assert.rejects(sendToStrava(ride, null, () => {}), /blocked the Strava window/);
  assert.match(opened, /^\/api\/strava\/start\?state=[a-z0-9]{16}$/);
});
