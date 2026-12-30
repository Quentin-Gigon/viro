// Your best ride on a course, replayed beside you as a ghost.
import { between } from './motion.mjs';

// The most saved rides to open when looking for the best one, so that a long history cannot slow the start.
const LOOK = 8;

/**
 * The ride to beat: the quickest to the end of the course. As long as no ride got that far, the quickest over
 * most of the longest one, so that a short sprint never counts as the best.
 * rides: summaries from the history. load(id): that ride with its samples.
 */
export async function bestRide(route, rides, load) {
  const same = rides.filter((r) => r.route === route.id && r.elapsed >= 60);
  const farthest = Math.max(0, ...same.map((r) => r.distance));
  const goal = farthest >= route.length ? route.length : farthest * 0.8;
  const able = same
    .filter((r) => r.distance >= goal)
    .sort((a, b) => b.distance / b.elapsed - a.distance / a.elapsed);
  let best = null,
    record = Infinity;
  for (const { id, elapsed } of able.slice(0, LOOK)) {
    const ride = await load(id).catch(() => null);
    if (!ride?.samples?.length) continue;
    const time = ride.samples.find((s) => s.distance >= goal)?.t ?? elapsed;
    if (time < record) {
      record = time;
      best = ride;
    }
  }
  return best && new Ghost(best.samples);
}

export class Ghost {
  constructor(samples) {
    this.points = [{ time: 0, distance: 0, speed: 0, rpm: null, watts: 0 }];
    for (const { t: time, distance, speed, rpm, watts } of samples) {
      const last = this.points.at(-1);
      this.points.push({
        time,
        distance,
        speed: speed ?? (distance - last.distance) / (time - last.time),
        rpm,
        watts,
      });
    }
  }

  // Where it was, and how it was riding, after so many seconds. Null once its ride is over.
  at(time) {
    const p = this.points;
    let a = 0,
      b = p.length - 1;
    if (time > p[b].time) return null;
    while (b > a + 1) {
      const mid = (a + b) >> 1;
      if (p[mid].time <= time) a = mid;
      else b = mid;
    }
    return { ...between(p[a], p[b], time), cadence: p[b].rpm, coasting: !(p[b].watts > 0) };
  }
}
