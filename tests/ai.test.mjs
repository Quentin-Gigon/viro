import test from 'node:test';
import assert from 'node:assert/strict';
import { planFrom, question, SCHEMA } from '../studio/ai.mjs';

const step = (over = {}) => ({ label: 'Steady', minutes: 10, from: 60, to: 60, cue: '', ...over });
const answer = (steps, over = {}) => JSON.stringify({ title: 'Easy', note: 'Because', steps, ...over });

test('an answer becomes a workout in the rider’s own watts', () => {
  const p = planFrom(answer([step({ from: 40, to: 60 }), step({ minutes: 0.5, from: 120, to: 120 })]), 250, 'biel');
  assert.deepEqual(p.steps.map((s) => [s.seconds, s.from, s.to]), [[600, 100, 150], [30, 300, 300]]);
  assert.equal(p.source, 'ai');
  assert.equal(p.route, 'biel');
});
test('a day off is an answer too', () => {
  assert.deepEqual(planFrom(answer([]), 250), { rest: true, title: 'Easy', note: 'Because' });
});
test('an answer that cannot be ridden is refused', () => {
  for (const bad of [
    'Sure! Here is a ride',
    'null',
    '{}',
    answer([step({ from: 900 })]),
    answer([step({ to: '60' })]),
    answer([step({ minutes: 0 })]),
    answer([step({ minutes: -5 })]),
    answer([step({ minutes: 1 })]),
    answer([null]),
    answer([step({ minutes: 1000 })]),
    answer(Array.from({ length: 501 }, () => step({ minutes: 1 }))),
  ])
    assert.throws(() => planFrom(bad, 250), Error, bad.slice(0, 60));
});
test('targets stay within what Viro can ride, and text stays short', () => {
  const p = planFrom(answer([step({ from: 20, to: 200, label: 'x'.repeat(99), cue: 'y\n'.repeat(300) })], { title: 't'.repeat(99) }), 500);
  assert.deepEqual([p.steps[0].from, p.steps[0].to], [100, 800]);
  assert.equal(p.steps[0].label.length, 42);
  assert.ok(p.steps[0].cue.length <= 180 && p.title.length === 70);
});
test('the AI is told only what the rider was told it gets', () => {
  const ride = { id: 'r1', startedAt: 0, title: 'Ride', elapsed: 1800, avgPower: 150, np: 160, avgHr: 130, rpe: 5, note: 'ok', route: 'secret', samples: [1] };
  const s = { agenda: { date: '2027-01-02', history: Array(20).fill(ride) }, settings: { ftp: 250, kg: 70, voice: true } };
  const q = JSON.parse(question(s, 'easy'));
  assert.deepEqual(Object.keys(q), ['today', 'ftpWatts', 'weightKg', 'todaysCoach', 'recentRides', 'riderAsks']);
  assert.equal(q.recentRides.length, 12);
  assert.deepEqual(Object.keys(q.recentRides[0]), ['date', 'title', 'minutes', 'averageWatts', 'normalizedWatts', 'averageHeartRate', 'effort', 'note']);
});
test('the schema is strict all the way down, as both providers want', () => {
  const walk = (o) => {
    if (o.type === 'object') {
      assert.equal(o.additionalProperties, false);
      assert.deepEqual(o.required, Object.keys(o.properties));
      Object.values(o.properties).forEach(walk);
    }
    if (o.items) walk(o.items);
  };
  walk(SCHEMA);
});
