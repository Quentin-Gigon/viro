import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Session, BREATHER, rampResult, summarize, canRecover } from '../studio/session.mjs';
import { course } from '../studio/routes.mjs';
import { library, total, validateSteps, RAMP } from '../studio/workouts.mjs';

const city = course(JSON.parse(readFileSync(new URL('../studio/routes/zurich.json', import.meta.url))));
const time = Date.UTC(2026, 8, 1, 6);
const plan = (ftp) => library(ftp).find((p) => p.id === RAMP);

// A rider who holds every target up to `limit` watts and then stalls within a few seconds, as legs do in ERG.
function ride(ftp, limit, { mode = 'erg', until = () => false, after = { watts: 90, rpm: 80 } } = {}) {
  const r = new Session(plan(ftp), city, mode, 'trainer', { kg: 70, ftp, hills: 0 });
  let rpm = 88;
  r.tick(0.1, time, { watts: 60, rpm, hr: 120 });
  for (let n = 1; n < 4000 && !r.done && r.phase !== 'paused' && !until(r); n++) {
    const ramp = r.step.ramp;
    if (ramp && r.target > limit) rpm = Math.max(0, rpm - 12);
    const legs = !ramp ? (r.step.index ? after : { watts: r.target, rpm: 88 }) : { watts: rpm > 40 ? r.target : 0, rpm };
    r.tick(1, time + n * 1000, { hr: 150, ...legs });
  }
  return r;
}

test('the ramp starts easy, rises by the minute and stays inside what a trainer is asked for', () => {
  for (const ftp of [50, 213, 600]) {
    const p = plan(ftp),
      ramp = p.steps.filter((s) => s.ramp);
    if (ftp > 90) validateSteps(p.steps);
    assert.ok(ramp.every((s) => s.seconds === 60 && s.from === s.to && s.from >= 30 && s.from <= 800));
    assert.ok(ramp.every((s, i) => !i || s.from >= ramp[i - 1].from));
    // Enough steps for a rider whose FTP is a third above the setting, up to the 800 W that Viro asks for.
    assert.ok(ramp.at(-1).from >= Math.min(760, ftp * 1.33 * 1.33), ftp + ': ' + ramp.at(-1).from);
  }
  assert.equal(total(plan(213)), 35 * 60);
  assert.equal(plan(213).steps[1].from, 98);
  assert.equal(plan(213).mode, 'erg');
  assert.equal(plan(200).steps.find((s) => s.from >= 200).cue, 'Hold this minute for an FTP of 150 W.');
});

test('legs that give up end the ramp instead of pausing the ride, with the load off and a minute to breathe', () => {
  const r = ride(200, 268, { until: (r) => r.samples.length > 600 && !r.step.ramp });
  assert.equal(r.phase, 'active');
  assert.equal(r.step.label, 'Cool-down');
  assert.ok(r.target < 100, String(r.target));
  assert.ok(r.grace > BREATHER - 2);
  // 268 W is step 15 of 200 W: 5 minutes of warm-up, 15 steps, and a few seconds of the next one.
  assert.ok(r.elapsed > 1200 && r.elapsed < 1210, String(r.elapsed));
  assert.equal(r.plan.steps.length, 1 + 16 + 1);
  assert.equal(r.planned, total(r.plan));
  // Between holding 260 W for a minute and the few seconds at 272 W.
  const { best, ftp, early, topped } = rampResult(r.record());
  assert.ok(best >= 260 && best <= 263, String(best));
  assert.equal(ftp, Math.round(best * 0.75));
  assert.ok(!early && !topped);
  assert.equal(r.step.cue, 'Your FTP comes out at ' + ftp + ' W. Spin easily now.');
  assert.equal(r.warning, ''); // the ride is not about to pause, so there is nothing to warn of
  // Out of breath: no pause for the best part of a minute, then the usual one.
  const at = r.elapsed;
  for (let n = 1; r.phase === 'active' && n < 100; n++) r.tick(1, time + (at + n) * 1000, { watts: 0, rpm: 0, hr: 170 });
  assert.equal(r.phase, 'paused');
  assert.ok(r.autoPaused);
  assert.ok(r.elapsed - at > BREATHER - 3 && r.elapsed - at < BREATHER + 4, String(r.elapsed - at));
});

test('the whole test counts as complete, and its result can be read back from the saved ride', () => {
  const r = ride(213, 300);
  assert.ok(r.done);
  assert.equal(r.endMessage, 'Workout complete');
  const saved = JSON.parse(JSON.stringify(r.record()));
  assert.ok(Math.abs(saved.elapsed - saved.planned) < 0.01);
  assert.equal(rampResult(saved).ftp, rampResult(r.record()).ftp);
  assert.ok(summarize(saved).np > 0);
  // Not from any other ride, whatever its steps are called.
  assert.equal(rampResult({ ...saved, workoutId: 'my-ramp' }), null);
});

test('stopping is only an ending in the ramp, and the rider can end it too', () => {
  const warm = ride(200, 268, { until: (r) => r.elapsed > 60 });
  for (let n = 1; n <= 4; n++) warm.tick(1, time + (100 + n) * 1000, { watts: 0, rpm: 0 });
  assert.equal(warm.phase, 'paused');
  assert.equal(warm.plan.steps.length, 27);
  assert.equal(rampResult(warm.record()), null);
  // "Next step" in the ramp is the way to the cool-down, not to a harder step.
  const early = ride(200, 900, { until: (r) => r.elapsed > 430 });
  assert.equal(early.step.label, 'Step 3');
  early.stepNext();
  assert.equal(early.step.label, 'Cool-down');
  assert.equal(early.phase, 'active');
  assert.equal(rampResult(early.record()).early, true);
  assert.equal(early.step.cue, 'Test over. Spin easily now.');
  // With sensors only, the end is when the pedals stop.
  const plain = ride(200, 230, { mode: 'observe', until: (r) => r.elapsed > 600 && !r.step.ramp });
  assert.equal(plain.phase, 'active');
  assert.ok(rampResult(plain.record()).ftp > 160);
  // A signal that drops is still a pause: the rider did not give up.
  const lost = ride(200, 900, { until: (r) => r.elapsed > 700 });
  lost.tick(1, time + 701000, { watts: null });
  assert.equal(lost.phase, 'paused');
  assert.ok(lost.step.ramp);
});

test('a rider who finishes every step is told so, and a pause is never part of the best minute', () => {
  const strong = ride(100, 900);
  assert.ok(strong.done);
  const result = rampResult(strong.record());
  assert.equal(result.topped, true);
  assert.equal(result.best, 190);
  const r = ride(200, 900, { until: (r) => r.elapsed >= 900.05 });
  const before = rampResult(r.record()).best;
  // A pause in the middle of the next step. Thirty hard seconds on each side of it are not a minute.
  for (let n = 1; n <= 30; n++) r.tick(1, time + (900 + n) * 1000, { watts: 400, rpm: 90 });
  r.pause();
  r.arm();
  for (let n = 0; n < 30; n++) r.tick(n ? 1 : 0.1, time + (1500 + n) * 1000, { watts: 400, rpm: 90 });
  const after = rampResult(r.record()).best;
  assert.ok(after < 330 && after > before, before + ' then ' + after);
});

test('an interrupted test can go on in the ramp, but not once it has been cut short', () => {
  const day = '2026-09-01',
    settings = { ftp: 200 };
  const saved = (r) => ({ ...JSON.parse(JSON.stringify(r.checkpoint(day, time + r.elapsed * 1000 + 100))), state: 'interrupted' });
  const mid = saved(ride(200, 900, { until: (r) => r.elapsed > 700 }));
  assert.ok(canRecover(mid, plan(200), day, settings, mid.endedAt + 5000));
  const over = saved(ride(200, 268, { until: (r) => r.samples.length > 600 && !r.step.ramp }));
  assert.ok(!canRecover(over, plan(200), day, settings, over.endedAt + 5000));
});
