import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  Cranks,
  readPower,
  readIndoor,
  readHr,
  powerBytes,
  gradeBytes,
  ControlPoint,
  Trainer,
} from '../studio/bluetooth.mjs';
import { buttonBits, Bars } from '../studio/controls.mjs';
import { Session, RESTART_GRACE, coachAdvice, pressure, summarize, canRecover } from '../studio/session.mjs';
import { course, locate, advance } from '../studio/routes.mjs';
import { total, library, stepAt, buildZwo } from '../studio/workouts.mjs';
const data = (...b) => new DataView(Uint8Array.from(b).buffer);
const load = (id) =>
  course(JSON.parse(readFileSync(new URL('../studio/routes/' + id + '.json', import.meta.url))));
const city = load('zurich');
const p = {
  id: 'test',
  limited: true,
  cap: 130,
  hrLimit: 135,
  title: 'Flat',
  steps: [
    { label: 'warm', seconds: 300, from: 90, to: 120 },
    { label: 'easy', seconds: 900, from: 125, to: 125 },
    { label: 'cool', seconds: 300, from: 120, to: 90 },
  ],
};
const settings = { kg: 70, ftp: 225, hills: 50 };
const fresh = () => new Session(p, city, 'guided', 'trainer', settings);
const pedal = { watts: 107, rpm: 90, hr: 110 };
const time = Date.UTC(2026, 8, 1, 6);

test('FTMS optional fields, more-data flag, signed power and truncation', () => {
  assert.deepEqual(readIndoor(data(0x44, 2, 0x10, 0x0e, 180, 0, 0xf4, 1, 132)), {
    wheelSpeed: 10,
    rpm: 90,
    watts: 500,
    hr: 132,
  });
  assert.deepEqual(readIndoor(data(0x7f, 0, 0, 0, 170, 0, 0, 0, 1, 2, 3, 4, 5, 0xfd, 0xff)), {
    rpm: 85,
    watts: -3,
  });
  assert.deepEqual(readIndoor(data(0x41, 0, 105, 0)), { watts: 105 });
  assert.deepEqual(readIndoor(data(0x41, 0, 0)), {});
  assert.deepEqual(readIndoor(data(1)), {});
  assert.equal(readHr(data(0, 127)), 127);
  assert.equal(readHr(data(1, 3, 1)), 259);
  assert.equal(readHr(data(4, 118)), null);
  assert.equal(readHr(data(6, 120)), 120);
});
test('CP power, crank times, wheel data, wrapping counters', () => {
  const c = new Cranks();
  assert.deepEqual(readPower(data(32, 0, 125, 0, 255, 255, 0, 254), c), { watts: 125, rpm: null });
  assert.deepEqual(readPower(data(32, 0, 130, 0, 0, 0, 0, 2), c), { watts: 130, rpm: 60 });
  assert.equal(readPower(data(0x35, 0, 120, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 1, 0, 0, 5), c).rpm, 80);
  assert.equal(readPower(data(0, 0, 0xff, 0xff)).watts, -1);
  assert.deepEqual(readPower(data(0, 0)), {});
});
test('sensor fallback preserves measured zeros and expires stale values', () => {
  const t = new Trainer();
  t.ingest({ watts: 0, rpm: 0, hr: 85 }, 1000);
  assert.deepEqual(t.read(1001), { watts: 0, rpm: 0, hr: 85, wheelSpeed: null });
  t.ingest({ watts: 65535, hr: 0 }, 1199);
  assert.equal(t.read(1250).watts, 0);
  assert.equal(t.read(5200).watts, null);
  assert.equal(t.read(5200).hr, 85);
  assert.equal(t.read(8500).hr, null);
});
test('grade and power encoded little endian with ceilings, hardware steps', () => {
  assert.deepEqual([...powerBytes(287)], [5, 31, 1]);
  assert.deepEqual([...powerBytes(160, 129, [50, 1200, 5])], [5, 125, 0]);
  assert.throws(() => powerBytes(NaN));
  assert.throws(() => powerBytes(100, 90, [100, 500, 5]));
  assert.deepEqual([...gradeBytes(-2.5)], [17, 0, 0, 6, 255, 32, 11]);
  assert.throws(() => gradeBytes(NaN));
  assert.equal(new DataView(gradeBytes(100).buffer).getInt16(3, true), 800);
  assert.equal(pressure('guided', 6, 10, 100), 0);
  assert.equal(pressure('terrain', 6, 16, 100), 8);
  assert.equal(pressure('terrain', 6, 6, 50, false), 3);
});
class Point extends EventTarget {
  writes = [];
  status = 1;
  late = 2;
  async writeValueWithResponse(bytes) {
    this.writes.push([...bytes]);
    const result = this.status;
    if (!result) return;
    const emit = (opcode) => {
      this.value = data(128, opcode, result);
      this.dispatchEvent(new Event('characteristicvaluechanged'));
    };
    emit(99);
    setTimeout(() => emit(bytes[0]), this.late);
  }
}
test('write confirmation requires matching opcode, respects ordering, cancellation, declines and timeouts', async () => {
  const ch = new Point(),
    queue = new ControlPoint(ch, 55);
  await Promise.all([queue.send([0]), queue.send([7]), queue.send([5, 120, 0])]);
  assert.deepEqual(ch.writes, [[0], [7], [5, 120, 0]]);
  ch.status = 5;
  await assert.rejects(queue.send([0]), /Another app/);
  ch.status = null;
  await assert.rejects(queue.send([0]), /did not confirm/);
  ch.status = 1;
  const cancel = queue.send([7]);
  queue.cancelPending();
  assert.equal(await cancel, false);
  assert.equal(await queue.send([8, 1]), true);
  queue.close();
  assert.equal(await queue.send([7]), false);
});
test('one FTMS owner, no terrain messages in ERG, releases on pause and finish', async () => {
  const trainer = new Trainer(),
    ch = new Point();
  trainer.dev = { gatt: { connected: true } };
  trainer.ready = true;
  trainer.point = new ControlPoint(ch, 100);
  await trainer.begin('erg');
  await trainer.adjust({ pct: 8, watts: 140, cap: 135 }, true);
  assert.deepEqual(ch.writes, [[0], [7], [5, 135, 0]]);
  assert.equal(await trainer.easy(), true);
  assert.equal(ch.writes.at(-2)[0], 17);
  assert.deepEqual(ch.writes.at(-1), [8, 2]);
  await trainer.begin('guided');
  await trainer.adjust({ pct: -1, watts: 300, cap: 330 }, true);
  assert.equal(ch.writes.at(-1)[0], 17);
  await trainer.easy(true);
  assert.deepEqual(ch.writes.at(-1), [8, 1]);
});
test('power-only mode is observational, including across disconnect', async () => {
  const trainer = new Trainer(),
    ch = new Point();
  trainer.dev = { gatt: { connected: true, disconnect() {} } };
  trainer.ready = true;
  trainer.point = new ControlPoint(ch);
  await trainer.begin('observe');
  await trainer.adjust({ pct: 2, watts: 120, cap: 130 }, true);
  await trainer.disconnect();
  assert.deepEqual(ch.writes, []);
});
test('button packets read both shifters and reject malformed data', () => {
  assert.equal(buttonBits(data(0x23, 8, 255, 253, 3)), 256);
  assert.equal(buttonBits(data(0x23, 8, 255, 223, 3)), 4096);
  assert.equal(buttonBits(data(0x23, 26, 4, 8, 0, 16, 66)), 65536);
  assert.equal(buttonBits(data(0x23, 26, 8, 0)), null);
  assert.equal(buttonBits(data(0x0)), null);
});
test('a handlebar button counts once per press, however long it is held', () => {
  const presses = [];
  const bars = new Bars((p) => presses.push(p));
  const y = data(0x23, 8, 0xbf, 0xff, 3); // every bit set except 0x40
  assert.equal(buttonBits(y), 0x40);
  bars.read(y);
  bars.read(y); // still held
  bars.read(data(0x23, 8, 255, 255, 3)); // released
  bars.read(y);
  assert.deepEqual(presses, Array(2).fill({ button: 'Y', action: 'camera' }));
  bars.read(data(0x23, 8, 255, 253, 3)); // left shifter, Y released
  assert.deepEqual(presses.at(-1), { button: 'left shifters', action: 'down' });
  assert.equal(presses.length, 3);
});
test('workouts start only under power and finish on the exact active second', () => {
  const r = fresh();
  r.tick(1, time, { watts: 0 });
  assert.equal(r.startedAt, null);
  assert.equal(r.elapsed, 0);
  r.tick(0.1, time + 100, pedal);
  assert.equal(r.target, 90);
  for (let i = 1; i <= 1500; i++) r.tick(1, time + 100 + i * 1000, pedal);
  assert.equal(r.elapsed, 1500);
  assert.equal(r.samples.length, 1500);
  assert.ok(r.done);
  assert.equal(r.samples[300].target, 125);
  assert.equal(r.samples.at(-1).target, 90);
  assert.ok(r.distance > 8000 && r.distance < 13000);
  assert.equal(summarize(r.record()).np, 107);
  assert.ok(r.samples.every((v, i) => !i || v.distance >= r.samples[i - 1].distance));
});
test('pause, clocks, lost signal, low cadence and coasting', () => {
  const r = fresh();
  r.tick(0.1, time, pedal);
  r.tick(2, time + 2000, pedal);
  r.pause();
  r.tick(1, time + 3000, pedal);
  assert.equal(r.elapsed, 2.1);
  r.arm();
  r.tick(0.1, time + 5000, pedal);
  // A lost signal pauses at once, even in the first seconds.
  r.tick(0.4, time + 5400, { watts: null });
  assert.equal(r.phase, 'paused');
  r.arm();
  r.tick(0.1, time + 6000, pedal);
  // The first seconds after a start belong to the rider: still getting on the pedals is no reason to pause.
  for (let n = 1; n <= RESTART_GRACE; n++) r.tick(1, time + 6000 + n * 1000, { watts: 0 });
  assert.equal(r.phase, 'active');
  for (let n = 1; n <= 5; n++) r.tick(1, time + 16000 + n * 1000, { watts: 0 });
  assert.equal(r.phase, 'active');
  r.tick(1, time + 22000, { watts: 0 });
  assert.equal(r.phase, 'paused');
  const erg = new Session({ ...p, limited: false }, city, 'erg', 'trainer', settings);
  erg.tick(0.1, time, pedal);
  for (let n = 1; n <= RESTART_GRACE; n++) erg.tick(1, time + n * 1000, { ...pedal, rpm: 42 });
  assert.equal(erg.phase, 'active');
  for (let n = 1; n <= 3; n++) erg.tick(1, time + 10000 + n * 1000, { ...pedal, rpm: 42 });
  assert.equal(erg.phase, 'paused');
  assert.match(erg.endMessage, /Cadence/);
  erg.arm();
  erg.tick(4, time + 19000, pedal);
  assert.equal(erg.phase, 'paused');
});
test('only the rider ends a pause they chose; every other pause may end by pedalling', () => {
  const start = (extra) => {
    const r = new Session(p, city, 'guided', 'trainer', { ...settings, ...extra });
    r.tick(0.1, time, pedal);
    return r;
  };
  const stopped = (r) => {
    for (let n = 1; n <= RESTART_GRACE + 6; n++) r.tick(1, time + n * 1000, { watts: 0 });
    return r;
  };
  const chosen = start();
  chosen.pause();
  assert.equal(chosen.autoPaused, false);
  const r = stopped(start());
  assert.equal(r.autoPaused, true);
  assert.match(r.endMessage, /Pedal to carry on/);
  // Pedalling alone does not wake the session: the ride screen decides, once the trainer is safe.
  r.tick(1, time + 60000, pedal);
  assert.equal(r.phase, 'paused');
  r.arm();
  assert.equal(r.autoPaused, false);
  const silent = start();
  silent.tick(1, time + 1000, { watts: null });
  assert.equal(silent.autoPaused, true);
  assert.match(silent.endMessage, /Power signal lost. Pedal to carry on/);
  // With the setting off, the message asks for Resume instead.
  const byHand = stopped(start({ autoResume: false }));
  assert.equal(byHand.carriesOn, false);
  assert.match(byHand.endMessage, /resume when ready/);
});
test('coach limits are advice: every mode, full gears, skipping, no power clamp', () => {
  // A coach-limited plan rides in any mode the rider picks.
  for (const mode of ['guided', 'terrain', 'erg', 'observe'])
    assert.doesNotThrow(() => new Session(p, city, mode, 'trainer', settings));
  const r = fresh();
  r.tick(0.1, time, { ...pedal, hr: 136 });
  assert.match(r.warning, /Coach suggests/);
  for (let i = 0; i < 30; i++) r.shift(1);
  assert.equal(r.gear, 18, 'all 18 simulated gears, even while the coach alert shows');
  r.stepNext();
  assert.equal(total(r.plan), 1200 + 0.1, 'skip works in a coach-limited ride');
  const erg = new Session(p, city, 'erg', 'trainer', settings);
  erg.tick(0.1, time, pedal);
  for (let i = 0; i < 20; i++) erg.shift(1);
  assert.equal(erg.bias, 50, 'ERG bias goes past the coach cap of 130 W');
  assert.ok(erg.canErg);
  const terrain = new Session(p, city, 'terrain', 'trainer', settings);
  assert.equal(terrain.pct, pressure('terrain', 6, terrain.grade, 50), 'hills are felt');
});
test('coach advice never blocks: rest, pending, logged and limited days only suggest', () => {
  assert.match(coachAdvice({ today: { status: 'rest' } }), /Coach suggests a rest day/);
  assert.match(coachAdvice({ today: { status: 'pending' } }), /Ride whatever you like/);
  assert.match(coachAdvice({ today: { status: 'other' } }), /Coach suggests a different sport/);
  assert.match(
    coachAdvice({ today: { status: 'ready', id: 'a' }, history: [{ workoutId: 'a', elapsed: 1300 }] }),
    /logged. Ride again/,
  );
  assert.equal(
    coachAdvice({ today: { status: 'ready', id: 'c', limited: true, note: 'Resting HR up.' }, history: [] }),
    'Coach suggests an easy, shorter ride on a flat road today: Resting HR up.',
  );
  assert.equal(coachAdvice({ today: { status: 'ready', id: 'b' }, history: [] }), null);
  assert.equal(coachAdvice({ today: null, history: [] }), null);
});
test('route interpolation, repeated laps, and physics held against expected direction', () => {
  for (const id of ['zurich', 'buchenegg', 'alpine']) {
    const r = load(id),
      prior = locate(r, r.length - 0.05),
      after = locate(r, r.length + 0.05);
    assert.ok(Math.abs(prior.ascent - after.ascent) < 0.1);
    // The lakefront starts another lap. The climbs turn round (tests/turn.test.mjs).
    assert.deepEqual([after.lap, after.back], id === 'zurich' ? [1, false] : [0, true]);
    assert.ok(Number.isFinite(after.mapX) && Number.isFinite(after.grade));
    assert.ok(locate(r, 0).altitude > 400);
  }
  assert.ok(advance(7, 150, 6, 72, 0.1) < advance(7, 150, 0, 72, 0.1));
  assert.ok(advance(7, 150, -5, 72, 0.1) > advance(7, 150, 0, 72, 0.1));
});
test('the target moves by 5 W in any mode that has one, past the coach’s ceiling if the rider wants', () => {
  const r = fresh();
  r.tick(0.1, time, pedal);
  assert.equal(r.target, 90);
  assert.equal(r.nudge(1), true);
  assert.equal(r.target, 95);
  assert.equal(r.gear, 6); // the number to ride to, not the resistance
  for (let n = 0; n < 20; n++) r.nudge(1);
  assert.equal(r.bias, 50);
  assert.equal(r.target, 140); // the plan's ceiling is 130 W
  const free = new Session({ id: 'open', title: 'Open', steps: [] }, city, 'terrain', 'trainer', settings);
  free.tick(0.1, time, pedal);
  assert.equal(free.nudge(1), false);
});
test('ZWO export and interpolation never silently change coach watts', () => {
  const xml = buildZwo({ ...p, title: 'A & B' }, 235);
  assert.match(xml, /A &amp; B/);
  assert.match(xml, /Power="0.53191"/);
  assert.equal(stepAt(p, 150).watts, 105);
  assert.equal(stepAt(p, 301).watts, 125);
  assert.equal(stepAt({ ...p, cap: 110 }, 301).watts, 110); // the plan as written keeps to its own ceiling
  assert.equal(stepAt(p, 301, 60).watts, 185); // what the rider adds is theirs
  assert.equal(stepAt(p, 1500), null);
  assert.equal(total(library(235)[1]), 1200);
});

test('pausing during an FTMS request never starts or restores resistance later', async () => {
  for (const pauseAfter of [1, 2]) {
    const trainer = new Trainer(),
      ch = new Point();
    ch.late = 20;
    trainer.dev = { gatt: { connected: true } };
    trainer.ready = true;
    trainer.point = new ControlPoint(ch, 250);
    const start = trainer.begin('guided');
    while (ch.writes.length < pauseAfter) await new Promise((r) => setTimeout(r, 2));
    await Promise.all([start, trainer.easy()]);
    assert.equal(trainer.active, false);
    assert.deepEqual(
      ch.writes.map((b) => b[0]),
      pauseAfter === 1 ? [0] : [0, 7, 17, 8],
    );
    assert.ok(ch.writes.filter((v) => v[0] === 17).every((v) => v[3] === 0 && v[4] === 0));
    await trainer.easy(true);
    const n = ch.writes.length;
    await trainer.begin('observe');
    await trainer.easy(true);
    assert.equal(ch.writes.length, n);
  }
});
test('unconfirmed release blocks re-engagement until reconnection', async () => {
  const trainer = new Trainer(),
    ch = new Point();
  trainer.dev = { gatt: { connected: true } };
  trainer.ready = true;
  trainer.point = new ControlPoint(ch, 100);
  await trainer.begin('erg');
  ch.status = 4;
  assert.equal(await trainer.easy(), false);
  await assert.rejects(trainer.begin('erg'), /Reconnect/);
  trainer.reset();
  assert.equal(trainer.releaseFailed, false);
});
test('trace skips missing measurements, preserves coasting and names workout steps', async () => {
  const { trace, splits, review } = await import('../studio/review.mjs');
  const samples = [
    { block: '<test>', t: 1, at: 1000, watts: 0, target: 90, rpm: 0 },
    { t: 2, at: 2000, watts: 100, target: 100, rpm: 90 },
    { t: 3, at: 3000, watts: null, target: 100 },
    { block: 'Cool-down', t: 4, at: 4000, watts: 50, rpm: 60, hr: 100 },
  ];
  const d = trace(samples, 'watts', 120, 4);
  assert.equal(d.match(/M/g).length, 2);
  assert.match(d, /100.00/);
  const b = splits(samples);
  assert.equal(b.length, 2);
  assert.equal(b[0].watts, 50);
  assert.equal(b[0].hr, undefined);
  assert.equal(b[1].hr, 100);
  const html = review({ elapsed: 4, samples });
  assert.ok(html.includes('&lt;test&gt;') && !html.includes('<test>'));
  const r = fresh();
  r.tick(0.1, time, pedal);
  for (let i = 1; i <= 301; i++) r.tick(1, time + 1000 * i, pedal);
  assert.equal(r.samples.filter((s) => s.block).length, 2);
  assert.equal(r.samples[300].block, 'easy');
  const paused = r.samples.slice(0, 40).map((s, i) => ({ ...s, at: s.at + (i >= 20 ? 5000 : 0) }));
  assert.equal(summarize({ samples: paused }).np, null);
});

test('an interrupted ride uses a fresh start, preserves active seconds and rejects a changed prescription', async () => {
  const { canRecover } = await import('../studio/session.mjs');
  const day = '2026-09-01';
  const plan = { ...p, source: 'coach', status: 'ready', updated: 15, date: day };
  const make = () => new Session(plan, city, 'guided', 'trainer', settings);
  const a = make();
  a.tick(0.1, time, pedal);
  for (let i = 1; i <= 12; i++) a.tick(1, time + i * 1000, pedal);
  a.shift(1);
  const saved = { ...a.checkpoint(day, time + 12000), state: 'interrupted' };
  assert.ok(canRecover(saved, plan, day, settings, time + 32000));
  assert.ok(!canRecover(saved, { ...plan, updated: 16 }, day, settings, time + 32000));
  assert.ok(!canRecover(saved, { ...plan, status: 'rest' }, day, settings, time + 32000));
  assert.ok(!canRecover(saved, plan, '2026-09-02', settings, time + 32000));
  assert.ok(!canRecover({ ...saved, state: 'queued' }, plan, day, settings, time + 32000));
  const b = make();
  b.recover(saved, day, time + 32000);
  assert.equal(b.id, a.id);
  assert.equal(b.distance, saved.distance);
  assert.equal(b.gear, 6);
  b.tick(0.1, time + 32000, { watts: 0 });
  assert.equal(b.phase, 'waiting');
  assert.equal(b.samples.length, 12);
  b.tick(0.1, time + 34000, pedal);
  b.tick(1, time + 35000, pedal);
  assert.equal(b.samples.length, 13);
  assert.equal(b.samples.at(-1).t, 13);
  assert.equal(b.samples.filter((s) => s.block).length, 1);
  assert.equal(b.startedAt, time);
  assert.ok(b.samples.at(-1).at - b.samples.at(-2).at > 20000);
});
