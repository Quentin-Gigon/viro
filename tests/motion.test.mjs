import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { RideMotion } from '../studio/motion.mjs';
import { Session } from '../studio/session.mjs';
import { advance, course } from '../studio/routes.mjs';

const load = (id) =>
  course(JSON.parse(readFileSync(new URL('../studio/routes/' + id + '.json', import.meta.url))));
const snapshot = (elapsed, speed = 8) => ({ elapsed, distance: speed * elapsed, speed });
const flat = { id: 'test', title: 'Test', limited: true, steps: [] };
const settings = { kg: 75, ftp: 220, hills: 35 };
const start = Date.UTC(2026, 0, 1);

test('camera advances at the display rate even when trainer ticks arrive a little early or late', () => {
  for (const hz of [30, 60, 90, 120]) {
    const motion = new RideMotion(snapshot(0));
    let tick = 0,
      now = 0,
      last;
    for (let frame = 0; frame <= hz * 12; frame++) {
      const t = (frame * 1000) / hz;
      while (now + 200 + [9, -4, -8, 3][tick % 4] <= t + 5) {
        now += 200 + [9, -4, -8, 3][tick % 4];
        motion.record(snapshot(now / 1000), now);
        tick++;
      }
      const value = motion.sample(t);
      assert.ok(value.distance <= (now / 1000) * 8 + 1e-8);
      if (last && t > 500) {
        assert.ok(
          Math.abs(value.distance - last.distance - 8 / hz) < 1e-8,
          'no repeated positions or jumps',
        );
        assert.ok(Math.abs(value.time - last.time - 1 / hz) < 1e-8);
      }
      last = value;
    }
    assert.ok(motion.points.length < 5);
  }
});

test('the camera respects measured distance during a stop, suspension, pause and restart', () => {
  const motion = new RideMotion(snapshot(0));
  const stop = { elapsed: 0.2, distance: 0.08, speed: 0 };
  motion.record(stop, 200);
  let previous = 0;
  for (let i = 0; i < 500; i++) {
    const pos = motion.sample(i);
    assert.ok(pos.distance >= previous - 1e-9 && pos.distance <= stop.distance + 1e-9);
    previous = pos.distance;
  }
  assert.equal(motion.sample(60000).distance, stop.distance);
  motion.reset(stop);
  const parked = { distance: stop.distance, speed: 0, time: stop.elapsed };
  assert.deepEqual(motion.sample(75000), parked);
  motion.record({ elapsed: 0.3, distance: 0.09, speed: 0.2 }, 75000);
  assert.deepEqual(motion.sample(75010), parked);
  assert.ok(motion.sample(75210).distance > parked.distance);
  assert.equal(motion.sample(76000).distance, 0.09);
});

test('rendering at 120 Hz leaves telemetry, trainer commands and the sample clock unchanged', () => {
  const route = load('zurich');
  for (const source of ['trainer', 'demo']) {
    const rider = new Session(flat, route, 'guided', source, settings);
    const control = new Session(flat, route, 'guided', source, settings);
    const motion = new RideMotion(rider);
    let distance = 0;
    for (let n = 1; n <= 350; n++) {
      const power = n % 30 < 5 ? 0 : 100 + (n % 25);
      const input = { watts: power, rpm: power ? 84 : 0, hr: 110 };
      const now = n * 200;
      for (const run of [control, rider]) run.tick(0.2, start + now, input);
      if (rider.active) motion.record(rider, now);
      for (let frame = 0; frame < 24; frame++) {
        const pos = motion.sample(now + (frame * 1000) / 120);
        assert.ok(pos.distance >= distance - 1e-8 && pos.distance <= rider.distance + 1e-8);
        assert.ok(pos.time <= rider.elapsed);
        distance = pos.distance;
      }
      assert.equal(rider.pct, control.pct);
      assert.equal(rider.target, control.target);
      assert.equal(rider.samples.length, Math.floor(rider.elapsed));
    }
    assert.deepEqual(
      { ...rider.record(start + 70000), id: null },
      { ...control.record(start + 70000), id: null },
    );
  }
});

test('low climbing power converges to the physical speed and zero power still stops', () => {
  for (const grade of [8, 12, 20]) {
    let speed = 0;
    for (let i = 0; i < 1000; i++) speed = advance(speed, 75, grade, 75, 0.1);
    const required =
      speed * ((75 + 9) * 9.80665 * (0.004 + grade / 100) + 0.5 * 1.18 * 0.335 * speed ** 2);
    assert.ok(Math.abs(required - 75 * 0.967) < 0.001);
    for (let i = 0; i < 100; i++) speed = advance(speed, 0, grade, 75, 0.1);
    assert.equal(speed, 0);
    assert.ok(advance(0, 0, grade, 75, 0.1) === 0);
    assert.ok(advance(0.1, 1, grade, 200, 0.1) > 0);
    assert.ok(advance(0, 800, grade, 75, 0.1) <= 0.135);
  }
});

test('easy power makes continuous progress over both complete Swiss climbs and back down', () => {
  for (const [id, source] of [
    ['buchenegg', 'demo'],
    ['alpine', 'trainer'],
  ]) {
    const route = load(id);
    const run = new Session(flat, route, 'guided', source, settings);
    run.manualPower = 75;
    for (let i = 1; i <= 14400 && run.position.lap === 0; i++) {
      const before = run.distance;
      run.tick(1, start + i * 1000, { watts: 75, rpm: 82 });
      assert.ok(run.distance > before, id + ' stalled at ' + before);
      assert.equal(run.pct, 0);
    }
    assert.equal(run.position.lap, 1);
    assert.ok(run.samples.every((s) => s.watts === 75));
  }
});
