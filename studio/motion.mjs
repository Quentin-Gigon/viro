// Keep the camera one 200 ms trainer tick behind, with a little room for timer jitter.
// Only confirmed positions enter this buffer. Rendering never advances the session.
const delay = 0.24;
const snapshot = ({ elapsed: time, distance, speed }) => ({ time, distance, speed });

// Where a bike is at a time between two known points {time, distance, speed}.
export function between(a, b, time) {
  const dt = b.time - a.time,
    x = (time - a.time) / dt;
  const travel = b.distance - a.distance;
  // Cubic Hermite interpolation matches the speed at each tick. Limiting the slopes
  // keeps motion monotone even if coasting comes to a complete stop mid-tick.
  const start = Math.min(a.speed * dt, 3 * travel);
  const end = Math.min(b.speed * dt, 3 * travel);
  const distance =
    a.distance + x * (start + x * (3 * travel - 2 * start - end + x * (start + end - 2 * travel)));
  return { time, distance, speed: a.speed + (b.speed - a.speed) * x };
}

export class RideMotion {
  constructor(run) {
    this.reset(run);
  }

  reset(run) {
    this.points = [snapshot(run)];
  }

  record(run, now) {
    const p = this.points;
    if (run.elapsed <= p.at(-1).time) return;
    this.stamp = now;
    p.push(snapshot(run));
    // Keep a point before the presentation window even if a timer fired early.
    while (p.length > 2 && p[1].time < run.elapsed - delay - 0.1) p.shift();
  }

  sample(now) {
    const p = this.points;
    if (p.length === 1) return p[0];
    const last = p.at(-1);
    const time = last.time + (now - this.stamp) / 1000 - delay;
    if (time <= p[0].time) return p[0];
    if (time >= last.time) return last;
    const i = p.findIndex((point) => point.time >= time);
    return between(p[i - 1], p[i], time);
  }
}
