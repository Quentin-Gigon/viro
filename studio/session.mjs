import { clamp } from './bluetooth.mjs';
import { stepAt, total, RAMP, RAMP_SHARE } from './workouts.mjs';
import { advance, locate } from './routes.mjs';
import { RATIOS, START_GEAR } from './zwift.mjs';

export const MAX_RIDE = 43200;
// ERG switched on in a ride without a target never starts below this.
export const ERG_FLOOR = 100;
// The most ERG will hold. A coach's power ceiling is advice shown as an alert, never a clamp.
export const MAX_WATTS = 800;
// Seconds after the first pedal stroke, at the start or after a pause, in which the ride cannot pause itself.
export const RESTART_GRACE = 10;
// The same after the ramp of a test, for a rider who has nothing left.
export const BREATHER = 60;
// Where a one-way course turns round the rider takes it at 4 m/s, and brakes at 1.5 m/s² to get there.
const TURN_SPEED = 4,
  BRAKING = 1.5;
const r2 = (n) => Math.round(n * 100) / 100;
// The checkpoint contains recorded samples and a revision, never an executable exercise plan.
export function canRecover(saved, plan, day, settings, now = Date.now()) {
  const cp = saved?.checkpoint,
    last = saved?.samples?.at(-1);
  if (saved?.state !== 'interrupted' || saved.source !== 'trainer' || !cp || !last || !plan)
    return false;
  if (
    cp.day !== day ||
    cp.version !== 1 ||
    cp.updated !== (plan.updated ?? 0) ||
    saved.workoutId !== plan.id
  )
    return false;
  if (saved.route === 'custom' || cp.skipped || (plan.source === 'library' && cp.ftp !== settings.ftp))
    return false;
  if (plan.source === 'coach' && (plan.status !== 'ready' || plan.date !== day)) return false;
  if ((saved.planned ?? 0) !== total(plan) || saved.elapsed >= (total(plan) || MAX_RIDE)) return false;
  return (
    Number.isFinite(saved.distance) &&
    saved.distance >= 0 &&
    last.t === saved.samples.length &&
    last.t <= saved.elapsed &&
    saved.elapsed < last.t + 1 &&
    now >= saved.endedAt - 1000 &&
    saved.startedAt <= saved.endedAt &&
    now - saved.startedAt < 86400000 &&
    saved.samples.every((v, i) => v.t === i + 1 && Number.isFinite(v.watts))
  );
}
// The rider always has the last say. The coach only suggests: this text is advice, never a lock.
export function coachAdvice(agenda) {
  const p = agenda?.today;
  if (!p) return null;
  const why = p.note ? ' ' + p.note : '';
  if (p.status === 'pending') return 'Coach is waiting for the morning check. Ride whatever you like.';
  if (p.status === 'rest') return 'Coach suggests a rest day today.' + why;
  if (p.status === 'other') return 'Coach suggests a different sport today.' + why;
  if (p.status === 'ready' && agenda.history?.some((h) => h.workoutId === p.id && h.elapsed > 0))
    return (
      'Today’s coach session is logged. Ride again if you like' +
      (p.limited ? '; coach suggests keeping it easy and short' + (p.note ? ': ' + p.note : '.') : '.')
    );
  if (p.status === 'ready' && p.limited)
    return 'Coach suggests an easy, shorter ride on a flat road today' + (p.note ? ': ' + p.note : '.');
  return null;
}
export function pressure(mode, gear, grade, hills) {
  const road = mode === 'terrain' ? ((grade * hills) / 100) * (grade < 0 ? 0.5 : 1) : 0;
  return clamp(road + (gear - 6) * 0.5, -5, 8);
}
// The mean power of every stretch of so many seconds. A pause or a missing reading starts afresh.
function rolling(samples, seconds) {
  const means = [],
    segment = [];
  let sum = 0,
    last = null;
  for (const s of samples) {
    if (s.watts == null || (last && (s.t - last.t > 1.6 || s.at - last.at > 1800))) {
      segment.length = 0;
      sum = 0;
    }
    last = s;
    if (s.watts == null) continue;
    segment.push(s.watts);
    sum += s.watts;
    if (segment.length > seconds) sum -= segment.shift();
    if (segment.length === seconds) means.push(sum / seconds);
  }
  return means;
}
/** What a ramp test says about the rider's FTP. Null for any other ride, or without a minute of the ramp in it. */
export function rampResult(ride) {
  if (ride.workoutId !== RAMP) return null;
  let steps = 0,
    held = 0, // seconds of the last step
    ramping = false;
  for (const s of ride.samples || []) {
    if (s.block) {
      ramping = /^Step \d+$/.test(s.block);
      if (ramping) {
        steps++;
        held = 0;
      }
    }
    if (ramping) held++;
  }
  const best = Math.round(rolling(ride.samples || [], 60).reduce((most, watts) => Math.max(most, watts), 0));
  if (!best || steps * 60 - 60 + held < 60) return null;
  return {
    best,
    ftp: clamp(Math.round(best * RAMP_SHARE), 50, 600),
    early: steps < 4, // too few steps to go by
    topped: !ramping && held >= 60, // on to the cool-down without giving up: the ramp was too short
  };
}
export function summarize(r) {
  const average = (k) => {
    const measured = r.samples.filter((s) => Number.isFinite(s[k]));
    return measured.length ? measured.reduce((sum, s) => sum + s[k], 0) / measured.length : null;
  };
  const npWindows = rolling(r.samples, 30).map((watts) => watts ** 4);
  const targets = r.samples.filter((s) => s.target && s.watts != null);
  return {
    avgPower: average('watts'),
    avgHr: average('hr'),
    avgRpm: average('rpm'),
    np: npWindows.length
      ? Math.pow(npWindows.reduce((a, b) => a + b, 0) / npWindows.length, 0.25)
      : null,
    onTarget: targets.length
      ? Math.round(
          (100 *
            targets.filter((s) => Math.abs(s.target - s.watts) <= Math.max(10, s.target * 0.1)).length) /
            targets.length,
        )
      : null,
    workKj: Math.round(r.samples.reduce((sum, s) => sum + (s.watts || 0), 0) / 100) / 10,
  };
}

export class Session {
  constructor(plan, route, mode, source, settings) {
    if (mode === 'erg' && (!total(plan) || plan.steps.some((s) => s.free)))
      throw new Error('ERG needs a power target for every step.');
    this.plan = plan;
    this.route = route;
    this.mode = mode;
    this.source = source;
    this.demo = source === 'demo';
    this.settings = { ...settings };
    this.id = crypto.randomUUID();
    this.startedAt = null;
    this.elapsed = 0;
    this.speed = 0;
    this.distance = 0;
    this.bias = 0;
    this.samples = [];
    this.phase = 'waiting';
    this.gear = 6;
    // Simulated gears nudge the slope sent over FTMS. Virtual gears send a ratio over the trainer's Zwift service.
    this.virtual = false;
    this.still = 0;
    this.lowCadence = 0;
    this.grace = 0;
    this.rolling = false;
    // True after a pause the rider did not choose. Pedalling ends it, unless the rider has switched that off.
    this.autoPaused = false;
    this.planned = total(plan);
    this.position = locate(route, 0);
    this.nextSample = 1;
    this.manualPower = null;
    this.lastTarget = null;
    // The rider's ERG switch for this ride: null follows the ride mode. freeTarget holds ERG where no step sets one.
    this.erg = null;
    this.freeTarget = null;
    this.current = { watts: null, rpm: null, hr: null };
    this.endMessage = '';
  }
  checkpoint(day, now = Date.now()) {
    return {
      ...this.record(now),
      checkpoint: {
        day,
        version: 1,
        updated: this.plan.updated ?? 0,
        ftp: this.settings.ftp,
        skipped: this.planned !== total(this.plan),
      },
    };
  }
  recover(saved, day, now = Date.now()) {
    if (
      this.demo ||
      this.startedAt ||
      this.route.id !== saved.route ||
      !canRecover(saved, this.plan, day, this.settings, now)
    )
      throw new Error('Review today’s session before riding.');
    this.id = saved.id;
    this.startedAt = saved.startedAt;
    this.samples = saved.samples.slice();
    this.elapsed = saved.elapsed;
    this.distance = saved.distance;
    this.nextSample = this.samples.length + 1;
    this.position = locate(this.route, this.distance);
    this.lastSampleStep = stepAt(this.plan, this.samples.at(-1).t - 0.5)?.index;
    this.arm();
  }
  get step() {
    return stepAt(this.plan, this.elapsed, this.bias);
  }
  get active() {
    return this.phase === 'active';
  }
  get done() {
    return this.phase === 'done';
  }
  get duration() {
    return this.planned || MAX_RIDE;
  }
  get isErg() {
    return this.mode !== 'observe' && (this.erg ?? this.mode === 'erg');
  }
  // What the trainer is asked to do: ERG, or gears on the ride's road (an ERG ride switched off rides flat).
  get control() {
    return this.isErg ? 'erg' : this.mode === 'erg' ? 'guided' : this.mode;
  }
  get canErg() {
    return this.mode !== 'observe' && !this.done;
  }
  // True when ERG holds the rider's own target rather than a workout step's.
  get freeErg() {
    return this.isErg && this.step?.watts == null;
  }
  // Switch ERG for the rest of this ride. On: start from the last few seconds of power, rounded to 5 W.
  setErg(on) {
    on = !!on;
    if (!this.canErg || on === this.isErg) return false;
    this.erg = on;
    if (on) {
      const recent = this.samples.slice(-5).map((v) => v.watts).filter(Number.isFinite);
      if (!recent.length && Number.isFinite(this.current.watts)) recent.push(this.current.watts);
      const avg = recent.length ? recent.reduce((a, b) => a + b, 0) / recent.length : 0;
      this.freeTarget = clamp(Math.round(avg / 5) * 5, ERG_FLOOR, MAX_WATTS);
      this.setVirtual(false);
    } else {
      // Back to gears from a light gear, never a hard one.
      this.gear = Math.min(this.gear, 6);
    }
    return true;
  }
  get progress() {
    return this.planned ? this.elapsed / this.planned : this.position.progress;
  }
  get grade() {
    return this.position.grade;
  }
  get target() {
    return this.step?.watts ?? (this.isErg ? this.freeTarget : null);
  }
  get canShift() {
    return this.mode !== 'observe';
  }
  get carriesOn() {
    return this.settings.autoResume !== false;
  }
  get topGear() {
    return this.virtual ? RATIOS.length : 18;
  }
  // Switch between simulated and virtual gears, keeping roughly the same feel. ERG stays simulated.
  setVirtual(on) {
    on = !!on && !this.isErg;
    if (on === this.virtual) return false;
    this.virtual = on;
    this.gear = on
      ? clamp(START_GEAR + (this.gear - 6) * 2, 1, RATIOS.length)
      : clamp(6 + Math.round((this.gear - START_GEAR) / 2), 1, this.topGear);
    return true;
  }
  // With virtual gears the trainer gets the road alone; the ratio carries the gear.
  get pct() {
    return pressure(this.mode, this.virtual ? 6 : this.gear, this.grade, this.settings.hills);
  }
  get ratio() {
    return this.virtual ? RATIOS[this.gear - 1] : null;
  }
  get emulated() {
    const target =
      this.target ?? this.settings.ftp * 0.56 + (this.virtual ? (this.gear - START_GEAR) * 4.5 : (this.gear - 6) * 9);
    const watts =
      this.manualPower ??
      Math.round(
        Math.min(
          MAX_WATTS,
          target + 3 * Math.sin(this.elapsed / 2.4) + 4 * Math.sin(this.elapsed * 1.13),
        ),
      );
    return {
      watts,
      rpm: watts > 0 ? Math.round(87 + 3 * Math.cos(this.elapsed * 0.7)) : 0,
      // Only the website's demo rider has a heart rate (see showcase.mjs).
      hr: this.fakeHr ? this.fakeHr(watts) : null,
    };
  }
  get warning() {
    const s = this.current;
    if (this.phase === 'paused') return '';
    if (this.plan.hrLimit && s.hr >= this.plan.hrLimit) return 'Coach suggests easing off · heart rate';
    if (this.plan.cap && s.watts > this.plan.cap) return 'Coach suggests below ' + this.plan.cap + ' W';
    if (this.isErg && s.rpm != null && s.rpm < 55 && !(this.grace > 0))
      return this.step?.ramp ? 'Below 50 rpm the test ends' : 'Spin lightly · ERG will pause';
    return '';
  }
  shift(amount) {
    if (!this.canShift || this.done) return;
    if (this.freeErg) {
      this.freeTarget = clamp((this.freeTarget ?? ERG_FLOOR) + amount * 5, 50, MAX_WATTS);
    } else if (this.isErg) this.nudge(amount);
    else this.gear = clamp(this.gear + amount, 1, this.topGear);
  }
  // Move the workout's target by 5 W a step. Outside ERG that changes the number to ride to, not the trainer.
  nudge(amount) {
    if (this.done || this.step?.watts == null) return false;
    this.bias = clamp(this.bias + amount * 5, -100, Math.min(50, MAX_WATTS - (this.step.from || 0)));
    return true;
  }
  // auto: something other than the rider paused the ride, so pedalling may end the pause.
  pause(message, auto = false) {
    if (this.done) return;
    this.phase = 'paused';
    this.autoPaused = auto;
    this.speed = 0;
    this.still = 0;
    this.lowCadence = 0;
    this.endMessage = message || 'Paused';
  }
  arm() {
    if (this.done) return;
    this.phase = 'waiting';
    this.autoPaused = false;
    this.grace = 0;
    this.still = 0;
    this.lowCadence = 0;
    this.endMessage = '';
    this.speed = 0;
    this.gear = Math.min(this.gear, this.virtual ? START_GEAR : 6);
  }
  stepNext() {
    if (!this.active || !this.step?.next || this.endRamp()) return;
    // Shorten the current block without adding unperformed time to the recording.
    const block = this.step;
    this.plan = {
      ...this.plan,
      steps: this.plan.steps.map((s, i) =>
        i === block.index ? { ...s, seconds: block.elapsed, to: block.watts || 0 } : s,
      ),
    };
  }
  get timeLeft() {
    return Math.max(0, total(this.plan) - this.elapsed);
  }
  // The ramp of a test ends when the rider cannot hold it, or asks for the next step: straight to the cool-down.
  // The steps that were never ridden leave the plan, so the test counts as complete.
  endRamp() {
    const block = this.step;
    if (!block?.ramp) return false;
    this.plan = {
      ...this.plan,
      steps: this.plan.steps.flatMap((s, i) =>
        i === block.index ? { ...s, seconds: block.elapsed } : i > block.index && s.ramp ? [] : s,
      ),
    };
    this.planned = total(this.plan);
    this.coolDown();
    return true;
  }
  coolDown() {
    this.grace = BREATHER;
    this.still = this.lowCadence = 0;
    const result = rampResult(this.record());
    if (!result || result.early) return;
    const cue = 'Your FTP comes out at ' + result.ftp + ' W. Spin easily now.';
    this.plan = {
      ...this.plan,
      steps: this.plan.steps.map((s, i) => (i > 0 && !s.ramp ? { ...s, cue } : s)),
    };
  }
  tick(dt, now, values) {
    if (this.done || this.phase === 'paused') return;
    if (!Number.isFinite(dt) || dt <= 0) return;
    const say = (carryOn, byHand) => (this.carriesOn && !this.demo ? carryOn : byHand);
    if (dt > 3) {
      this.pause(say('The screen was inactive. Pedal to carry on.', 'Screen was inactive. Check the pedals, then resume.'), true);
      return;
    }
    const input = this.demo ? this.emulated : values;
    this.current = input;
    if (!this.active) {
      if (!(input.watts > 2)) return;
      this.phase = 'active';
      this.startedAt ??= now;
      dt = Math.min(dt, 0.1);
      // From a standstill the rider needs a moment to get up to speed before the ride may pause itself.
      this.grace = RESTART_GRACE;
    }
    if (input.watts == null) {
      this.pause(
        say('Power signal lost. Pedal to carry on when it is back.', 'Power signal lost. Check the connection and resume.'),
        true,
      );
      return;
    }
    // Rolling down a hill without pedalling is riding too, until the bike slows down at the bottom.
    // In a workout the clock waits for the legs, as it does everywhere else.
    this.rolling =
      !this.planned && !this.isErg && input.watts <= 2 && this.speed > 3 && (this.rolling || this.grade < -1);
    if (this.grace > 0) {
      this.grace = Math.max(0, this.grace - dt);
      this.still = this.lowCadence = 0;
    } else {
      this.still = input.watts <= 2 && !this.rolling ? this.still + dt : 0;
      this.lowCadence = this.isErg && input.rpm != null && input.rpm < 50 ? this.lowCadence + dt : 0;
    }
    // In the ramp of a test, legs that give up are the result and not a pause.
    if ((this.lowCadence > 2 || this.still >= (this.isErg ? 2 : 6)) && !this.endRamp()) {
      this.pause(
        this.lowCadence > 2
          ? say('Cadence dropped. Spin above 50 rpm to carry on.', 'Cadence dropped. Spin freely before you restart.')
          : say('Auto-paused. Pedal to carry on.', 'Auto-paused. Start pedalling and resume when ready.'),
        true,
      );
      return;
    }
    const end = this.planned ? total(this.plan) : MAX_RIDE;
    const remaining = Math.min(dt, Math.max(0, end - this.elapsed));
    const ramping = this.step?.ramp;
    // Physics runs independently of the display refresh rate, including on slower tablets.
    for (let left = remaining; left > 1e-8;) {
      const h = Math.min(left, 0.1, this.nextSample - this.elapsed);
      const old = this.speed;
      this.speed = advance(old, input.watts, this.grade, this.settings.kg, h);
      if (this.route.oneWay)
        this.speed = Math.min(this.speed, Math.sqrt(TURN_SPEED ** 2 + 2 * BRAKING * this.position.left));
      this.distance += (old + this.speed) * 0.5 * h;
      this.position = locate(this.route, this.distance);
      this.elapsed += h;
      left -= h;
      if (this.elapsed >= this.nextSample - 0.00001) {
        this.elapsed = this.nextSample;
        const step = stepAt(this.plan, Math.max(0, this.elapsed - 0.5), this.bias);
        const block = step && this.lastSampleStep !== step.index ? { block: step.label } : {};
        this.lastSampleStep = step?.index;
        this.samples.push({
          ...block,
          t: this.nextSample,
          at: Math.max(this.startedAt, Math.round(now - left * 1000)),
          distance: r2(this.distance),
          speed: r2(this.speed),
          altitude: r2(this.position.altitude),
          watts: Math.round(input.watts),
          rpm: input.rpm == null ? null : Math.round(input.rpm),
          hr: input.hr ?? null,
          target: step?.watts ?? (this.isErg ? this.freeTarget : null),
        });
        this.nextSample++;
      }
    }
    if (ramping && this.step && !this.step.ramp) this.coolDown(); // every step of the ramp done
    if (this.elapsed >= end - 0.00001) {
      this.phase = 'done';
      this.endMessage = this.planned ? 'Workout complete' : 'Ride limit reached';
    }
  }
  record(now = Date.now()) {
    return {
      id: this.id,
      title: this.plan.title,
      courseName: this.route.name,
      route: this.route.id,
      mode: this.mode,
      source: this.source,
      startedAt: this.startedAt,
      endedAt: now,
      elapsed: r2(this.elapsed),
      distance: r2(this.distance),
      ascent: r2(this.position.ascent),
      planned: this.planned || null,
      workoutId: this.plan.id,
      samples: this.samples,
    };
  }
}
