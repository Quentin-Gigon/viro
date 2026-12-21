import { clamp } from './bluetooth.mjs';
import { stepAt, total } from './workouts.mjs';
import { advance, locate } from './routes.mjs';
import { RATIOS, START_GEAR } from './zwift.mjs';

export const MAX_RIDE = 43200;
// ERG switched on in a ride without a target never starts below this.
export const ERG_FLOOR = 100;
// The most ERG will hold. A coach's power ceiling is advice shown as an alert, never a clamp.
export const MAX_WATTS = 800;
// Seconds after the first pedal stroke, at the start or after a resume, in which the ride cannot auto-pause.
export const RESTART_GRACE = 10;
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
export function summarize(r) {
  const average = (k) => {
    const measured = r.samples.filter((s) => Number.isFinite(s[k]));
    return measured.length ? measured.reduce((sum, s) => sum + s[k], 0) / measured.length : null;
  };
  const npWindows = [];
  let sum = 0;
  const segment = [];
  let last = null;
  for (const s of r.samples) {
    if (last && (s.t - last.t > 1.6 || s.at - last.at > 1800)) {
      segment.length = 0;
      sum = 0;
    }
    last = s;
    if (s.watts == null) {
      segment.length = 0;
      sum = 0;
      continue;
    }
    segment.push(s.watts);
    sum += s.watts;
    if (segment.length > 30) sum -= segment.shift();
    if (segment.length === 30) npWindows.push((sum / 30) ** 4);
  }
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
    return { watts, rpm: watts > 0 ? Math.round(87 + 3 * Math.cos(this.elapsed * 0.7)) : 0, hr: null };
  }
  get warning() {
    const s = this.current;
    if (this.plan.hrLimit && s.hr >= this.plan.hrLimit) return 'Coach suggests easing off · heart rate';
    if (this.plan.cap && s.watts > this.plan.cap) return 'Coach suggests below ' + this.plan.cap + ' W';
    if (this.isErg && s.rpm != null && s.rpm < 55) return 'Spin lightly · ERG will pause';
    return '';
  }
  shift(amount) {
    if (!this.canShift || this.done) return;
    if (this.freeErg) {
      this.freeTarget = clamp((this.freeTarget ?? ERG_FLOOR) + amount * 5, 50, MAX_WATTS);
    } else if (this.isErg) {
      this.bias = clamp(
        this.bias + amount * 5,
        -100,
        Math.min(50, MAX_WATTS - (this.step?.from || 0)),
      );
    } else this.gear = clamp(this.gear + amount, 1, this.topGear);
  }
  // auto: the ride paused itself because the rider stopped pedalling, so pedalling may restart it.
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
    if (!this.active || !this.step?.next) return;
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
  tick(dt, now, values) {
    if (this.done || this.phase === 'paused') return;
    if (!Number.isFinite(dt) || dt <= 0) return;
    if (dt > 3) {
      this.pause('Screen was inactive. Check the pedals, then resume.');
      return;
    }
    const input = this.demo ? this.emulated : values;
    this.current = input;
    if (!this.active) {
      if (!(input.watts > 2)) return;
      this.phase = 'active';
      this.startedAt ??= now;
      dt = Math.min(dt, 0.1);
      // Starting from rest, give the rider time to get up to cadence before auto-pause can fire again.
      this.grace = RESTART_GRACE;
    }
    if (input.watts == null) {
      this.pause('Power signal lost. Check the connection and resume.');
      return;
    }
    if (this.grace > 0) {
      this.grace = Math.max(0, this.grace - dt);
      this.still = this.lowCadence = 0;
    } else {
      this.still = input.watts <= 2 ? this.still + dt : 0;
      this.lowCadence = this.isErg && input.rpm != null && input.rpm < 50 ? this.lowCadence + dt : 0;
    }
    if (this.lowCadence > 2 || this.still >= (this.isErg ? 2 : 6)) {
      const carryOn = this.settings.autoResume !== false;
      this.pause(
        this.lowCadence > 2
          ? carryOn
            ? 'Cadence dropped. Spin freely above 50 rpm to carry on.'
            : 'Cadence dropped. Spin freely before you restart.'
          : carryOn
            ? 'Auto-paused. Start pedalling to carry on.'
            : 'Auto-paused. Start pedalling and resume when ready.',
        true,
      );
      return;
    }
    const end = this.planned ? total(this.plan) : MAX_RIDE;
    const remaining = Math.min(dt, Math.max(0, end - this.elapsed));
    // Physics runs independently of the display refresh rate, including on slower tablets.
    for (let left = remaining; left > 1e-8;) {
      const h = Math.min(left, 0.1, this.nextSample - this.elapsed);
      const old = this.speed;
      this.speed = advance(old, input.watts, this.grade, this.settings.kg, h);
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
