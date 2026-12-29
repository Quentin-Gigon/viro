// Before a ride: what the phone is told about the home screen, and how its presses come back.
import test from 'node:test';
import assert from 'node:assert/strict';
import { Lobby, lobby } from '../studio/lobby.mjs';
import { library, locked } from '../studio/workouts.mjs';
import { ROADS } from '../studio/routes.mjs';

const own = (n, title = 'Ride ' + n) => ({
  id: 'own-' + String(n).padStart(5, '0'),
  source: 'custom',
  title,
  steps: [{ label: 'Steady', seconds: 600, from: 150, to: 150 }],
});
const home = (over = {}) => {
  const plans = library(220);
  return {
    agenda: { today: null, history: [] },
    custom: [],
    settings: { ftp: 220, kg: 71 },
    trainer: { connected: true, control: true, known: false, name: 'KICKR CORE' },
    courses: [
      { id: 'zurich', key: 'zurich', name: 'Zürich Lakefront', length: 12900, up: 36 },
      { id: 'custom', key: 'gpx-1', name: 'My loop', length: 5000, up: 80.4 },
    ],
    route: { id: 'zurich', key: 'zurich' },
    plan: plans[0],
    mode: 'terrain',
    ...over,
  };
};
// What the Python server counts. The app's own server counts less.
const python = (value) => JSON.stringify(value).replace(/[^ -~]/g, '\\u0000').replace(/[,:]/g, '$& ').length;

test('the phone gets names to choose from, and nothing about past rides, settings or steps', () => {
  const s = home({ agenda: { today: null, history: [{ id: 'ride-000001', title: 'Secret ride', avgPower: 171 }] } });
  const v = lobby(s, 'home-12345678', { message: 'Hello' });
  assert.deepEqual([v.phase, v.demo, v.ready, v.workout, v.course, v.mode], ['home', false, true, 'open', 'zurich', 'terrain']);
  assert.equal(v.message, 'Hello');
  assert.deepEqual(v.courses[0], { id: 'zurich', name: 'Zürich Lakefront', facts: '12.9 km, 36 m up' });
  assert.deepEqual(v.workouts.map((p) => p.from), Array(v.workouts.length).fill('library'));
  assert.deepEqual(v.workouts[0], { id: 'open', title: 'Free ride', time: '', from: 'library' });
  const text = JSON.stringify(v);
  for (const secret of ['Secret ride', '171', '"kg"', '"ftp"', '"steps"', '"seconds"']) assert.ok(!text.includes(secret), secret);
});
test('the phone offers the same modes as the rider screen', () => {
  const [free, spin] = library(220);
  const trainer = { connected: true, control: true };
  const offered = (plan, t) => lobby(home({ plan, trainer: { name: 'T', ...t } }), 'home-12345678').modes;
  assert.deepEqual(offered(free, trainer), ['guided', 'terrain', 'observe']); // nothing for ERG to hold
  assert.deepEqual(offered(spin, trainer), ['guided', 'erg', 'terrain', 'observe']);
  assert.deepEqual(offered(spin, { connected: true, control: false }), ['observe']);
  assert.deepEqual(offered(spin, { connected: false, control: false }), ['guided', 'erg', 'terrain', 'observe']);
  assert.equal(locked('erg', { steps: [{ seconds: 60, free: true }] }, trainer), true);
});
test('a long list of own workouts always fits, newest first, and keeps the chosen one', () => {
  // The worst case for the size: every character is escaped.
  const custom = Array.from({ length: 300 }, (_, n) => own(n, 'ü'.repeat(70)));
  const s = home({ custom, plan: custom[290] });
  const v = lobby(s, 'home-12345678', { message: 'é'.repeat(500), done: 'é'.repeat(500) });
  assert.ok(python(v) < 7000, String(python(v)));
  const mine = v.workouts.filter((p) => p.from === 'own').map((p) => p.id);
  assert.ok(mine.includes(custom[290].id));
  assert.equal(mine[0], custom[0].id);
  assert.deepEqual(v.workouts.filter((p) => p.from === 'library').map((p) => p.id), library(220).map((p) => p.id));
  // Ordinary names: 40 of them, plus the chosen one.
  const plain = Array.from({ length: 300 }, (_, n) => own(n));
  const w = lobby(home({ custom: plain, plan: plain[290] }), 'home-12345678');
  assert.ok(python(w) < 7000, String(python(w)));
  assert.equal(w.workouts.filter((p) => p.from === 'own').length, 41);
});
test('built-in courses always fit on the phone, imported ones newest first, and the chosen one stays', () => {
  const roads = [...ROADS, 'aurora'].map((id) => ({ id, key: id, name: 'Aurora Valley', length: 175244.8, up: 2480 }));
  const gpx = Array.from({ length: 80 }, (_, n) => ({ id: 'custom', key: 'gpx-' + n, name: 'My ride home ' + n, length: 40000, up: 300 }));
  // Own workouts with names of every length: the most commas and colons that fit, which Python spaces out.
  for (let wide = 5; wide <= 60; wide += 5) {
    const custom = Array.from({ length: 60 }, (_, n) => own(n, 'x'.repeat(wide)));
    const v = lobby(home({ courses: roads, custom, plan: custom[50] }), 'home-12345678', { message: 'é'.repeat(200) });
    assert.ok(python(v) < 7000, wide + ': ' + python(v));
    assert.equal(v.courses.length, roads.length);
  }
  const v = lobby(home({ courses: [...roads, ...gpx], route: gpx[3] }), 'home-12345678');
  assert.ok(python(v) < 7000, String(python(v)));
  const keys = v.courses.map((c) => c.id);
  assert.deepEqual(keys.slice(0, roads.length), roads.map((r) => r.id));
  assert.equal(v.course, 'gpx-3');
  assert.equal(keys[roads.length], 'gpx-3');
  assert.equal(keys.at(-1), 'gpx-79');
  assert.ok(keys.length > roads.length + 25, String(keys.length));
});
test('the lobby handles each press once, starts a new count with a new key, and says goodbye', async () => {
  const sent = [],
    pressed = [];
  let reply = { key: 'one', commands: [] },
    screen = { id: 'x' };
  let outlives;
  globalThis.fetch = async (path, { body, keepalive }) => {
    sent.push([path, JSON.parse(body)]);
    outlives = keepalive;
    return { ok: true, json: async () => reply };
  };
  const phone = new Lobby(() => screen, (...a) => pressed.push(a));
  assert.match(phone.id, /^[A-Za-z0-9_-]{8,80}$/);
  const press = (n, action, pick) => ({ n, action, pick, time: 1 });
  await phone.pulse();
  reply = { key: 'one', commands: [press(11, 'workout', 'long'), press(12, 'start')] };
  await phone.pulse();
  await phone.pulse(); // the server repeats a press until it hears that it arrived
  assert.deepEqual(pressed, [['workout', 'long'], ['start', undefined]]);
  assert.equal(sent.at(-1)[1].ack, 12);
  // The server was restarted: it counts from one again.
  reply = { key: 'two', commands: [] };
  await phone.pulse();
  reply = { key: 'two', commands: [press(1, 'mode', 'erg')] };
  await phone.pulse();
  assert.deepEqual(pressed.at(-1), ['mode', 'erg']);
  // Somebody rides elsewhere: nothing here is for this screen.
  reply = { busy: true, commands: [press(2, 'start')] };
  await phone.pulse();
  assert.equal(pressed.length, 3);
  // Leaving the home screen is said once, and then it is quiet.
  screen = null;
  reply = {};
  const n = sent.length;
  await phone.pulse();
  await phone.pulse();
  assert.deepEqual(sent.slice(n), [['/api/live', { key: 'two', close: true }]]);
  assert.equal(outlives, false);
  // So is closing the page, with a request that the browser still sends when the page is gone.
  screen = { id: 'x' };
  reply = { key: 'last', commands: [] };
  await phone.pulse();
  await phone.leave(true);
  await phone.leave(true);
  assert.deepEqual(sent.slice(n + 2), [['/api/live', { key: 'last', close: true }]]);
  assert.equal(outlives, true);
  // Out of reach is no reason to stop.
  screen = { id: 'x' };
  globalThis.fetch = async () => {
    throw new TypeError('offline');
  };
  await phone.pulse();
  reply = { key: 'three', commands: [press(3, 'start')] };
  globalThis.fetch = async () => ({ ok: true, json: async () => reply });
  await phone.pulse();
  assert.equal(pressed.length, 4);
});
