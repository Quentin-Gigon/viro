import { clamp } from './bluetooth.mjs';
function nightLoop() {
  const p = [];
  for (let x = 0; x <= 10000; x += 25) {
    const a = (x * Math.PI) / 5000;
    p.push([
      x,
      1210 + 17 * Math.sin(a * 2) + 7 * Math.sin(a * 5) + 4 * Math.cos(a * 7),
      0.008 * Math.sin(a * 2),
      0.019 * Math.cos(a) + 0.005 * Math.cos(a * 3),
    ]);
  }
  return {
    id: 'aurora',
    name: 'Aurora Valley',
    subtitle: 'A loop under the northern lights',
    description:
      'Follow the glow through an imagined valley of ice and pines. A rolling figure eight with no summit to chase.',
    source: 'Original fantasy course',
    points: p,
  };
}
// A course that ends this many metres from its start is a loop. A recorded one rarely closes exactly.
const CLOSED = 250;
export function course(raw) {
  const points = raw.points;
  let up = 0,
    peak = -Infinity,
    low = Infinity,
    maxSlope = -Infinity,
    maxLat = -Infinity,
    maxLon = -Infinity,
    minLat = Infinity,
    minLon = Infinity;
  const gain = [];
  for (let i = 0; i < points.length; i++) {
    const [x, y, lat, lon] = points[i];
    if (i) {
      up += Math.max(0, y - points[i - 1][1]);
      maxSlope = Math.max(maxSlope, (100 * (y - points[i - 1][1])) / (x - points[i - 1][0]));
    }
    gain.push(up);
    peak = Math.max(y, peak);
    low = Math.min(y, low);
    minLat = Math.min(minLat, lat);
    maxLat = Math.max(maxLat, lat);
    minLon = Math.min(minLon, lon);
    maxLon = Math.max(maxLon, lon);
  }
  const cos = Math.cos(((minLat + maxLat) * Math.PI) / 360),
    w = Math.max(1e-7, (maxLon - minLon) * cos),
    h = Math.max(1e-7, maxLat - minLat);
  const scale = Math.min(212 / w, 112 / h),
    padX = (240 - w * scale) / 2,
    padY = (140 - h * scale) / 2;
  const map = points.map((p) => [padX + (p[3] - minLon) * cos * scale, padY + (maxLat - p[2]) * scale]);
  const first = points[0],
    last = points[points.length - 1],
    length = last[0];
  const path = map.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(1) + ',' + y.toFixed(1)).join('');
  const heights = points
    .map(
      ([x, y], i) =>
        (i ? 'L' : 'M') +
        ((x / length) * 500).toFixed(2) +
        ',' +
        (51 - ((y - low) * 44) / Math.max(1, peak - low)).toFixed(2),
    )
    .join('');
  // Ridden the other way, every descent is a climb.
  const down = up - (last[1] - first[1]);
  const oneWay = segment([first[2], first[3]], [last[2], last[3]]) > CLOSED;
  // key: which course it is. The ride logs know every imported one by the same id, "custom".
  return { key: raw.id, ...raw, length, up, down, oneWay, low, peak, maxSlope, gain, map, path, heights };
}
// The real roads in routes/*.json, in the order they are shown: Swiss lakes, hills and high passes, then an island.
// The ride logs only take these, "aurora" and "custom" (COURSES in bridge/store.py, courses in ios/Ride/RideStore.swift).
export const ROADS = ['zurich', 'leman', 'bielersee', 'buchenegg', 'chasseral', 'scheidegg', 'tremola', 'alpine', 'lanzarote'];
export async function getCourses() {
  const routes = await Promise.all(
    ROADS.map(async (id) => {
      const response = await fetch('./routes/' + id + '.json');
      if (!response.ok) throw new Error('Route data unavailable. Reconnect and refresh.');
      // Surveyed WGS84 roads (routes/SOURCES.md): rides on these may carry positions in exports.
      return course({ ...(await response.json()), surveyed: true });
    }),
  );
  return [...routes, course(nightLoop())];
}
// Where a ridden distance is on a course. A loop begins again. A one-way course goes there and back, as its road
// does: the rider turns round at the end, and again at the start. meters: from the start of the course.
// left: to the end of the loop, or to the next turn. turn: metres to the nearest turn, ahead or behind.
export function place({ length, oneWay }, distance) {
  const legs = Math.floor(distance / length),
    ridden = clamp(distance - legs * length, 0, length),
    left = length - ridden;
  if (!oneWay) return { lap: legs, back: false, meters: ridden, left, turn: Infinity };
  const back = legs % 2 === 1;
  return { lap: legs >> 1, back, meters: back ? left : ridden, left, turn: legs ? Math.min(ridden, left) : left };
}
export function locate(route, distance) {
  const { lap, back, meters: m, left, turn } = place(route, distance),
    points = route.points;
  let a = 0,
    b = points.length - 1;
  while (b > a + 1) {
    const mid = (a + b) >> 1;
    if (points[mid][0] <= m) a = mid;
    else b = mid;
  }
  const t = (m - points[a][0]) / (points[b][0] - points[a][0]);
  const lerp = (x, y) => x + (y - x) * t;
  const grade = (i) => (100 * (points[i + 1][1] - points[i][1])) / (points[i + 1][0] - points[i][0]);
  // Turning round takes the rider across the road, where it is level.
  const slope = lerp(grade(a), grade(Math.min(b, points.length - 2))) * Math.min(1, turn / 8);
  const altitude = lerp(points[a][1], points[b][1]),
    gain = lerp(route.gain[a], route.gain[b]);
  // The way back climbs what the way out went down from here to the end.
  const climbed = back ? 2 * route.up - gain - (points[points.length - 1][1] - altitude) : gain;
  return {
    grade: clamp(back ? 0 - slope : slope, -20, 20),
    altitude,
    lap,
    back,
    left,
    ascent: lap * (route.oneWay ? route.up + route.down : route.up) + climbed,
    progress: m / route.length,
    meters: m,
    mapX: lerp(route.map[a][0], route.map[b][0]),
    mapY: lerp(route.map[a][1], route.map[b][1]),
  };
}
// The next summit ahead on this lap: the highest point reached before the road
// drops 20 m again. Null on descents, flats and within 100 m of the top.
// back: the rider is on the way back of a one-way course.
export function crest(route, meters, back = false) {
  const points = route.points,
    here = locate(route, meters).altitude;
  let top = here,
    run = 0;
  for (let i = 0; i < points.length; i++) {
    const [x, y] = points[back ? points.length - 1 - i : i],
      ahead = back ? meters - x : x - meters;
    if (ahead <= 0) continue;
    if (y > top) {
      top = y;
      run = ahead;
    } else if (top - y > 20) break;
  }
  const rise = top - here;
  // A real climb: at least 25 m up at 2 % or more on average.
  return rise >= 25 && run >= 100 && rise / run >= 0.02 ? { meters: run, rise } : null;
}
export function advance(speed, watts, grade, kg, dt) {
  // Power balance at the rear wheel. Limit launch force and brake gently above 54 km/h.
  const mass = kg + 9,
    gravity = 9.80665,
    v = Math.max(0, speed);
  const power = Math.max(0, watts) * 0.967;
  const drive = Math.min(mass * 1.35, power / Math.max(v, 1.6));
  const drag = 0.5 * 1.18 * 0.335 * v * v,
    rolling = mass * gravity * 0.004,
    slope = mass * gravity * grade * 0.01;
  const brake = mass * Math.max(0, v - 15) * 1.4;
  if (v < 1.6 && slope > 0 && power > 0) {
    // A fixed launch speed can pin a pedalling rider at zero on steep pitches.
    // Solve vNext = coast + dt * power / (mass * vNext) for its positive root.
    // This stays stable from rest while still limiting launch acceleration.
    const coast = v - (dt * (drag + rolling + slope)) / mass;
    const next = (coast + Math.sqrt(coast ** 2 + (4 * power * dt) / mass)) / 2;
    return clamp(Math.min(next, v + (drive * dt) / mass), 0, 18);
  }
  return clamp(v + (dt * (drive - drag - rolling - slope - brake)) / mass, 0, 18);
}
const radians = Math.PI / 180;
function segment(a, b) {
  const dlat = (a[0] - b[0]) * radians,
    dlon = (a[1] - b[1]) * radians;
  const hav =
    Math.sin(dlat / 2) ** 2 +
    Math.cos(a[0] * radians) * Math.cos(b[0] * radians) * Math.sin(dlon / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(Math.min(1, hav)));
}
export function parseGpx(text, name = 'My route') {
  if (text.length > 5_000_000 || /<!DOCTYPE|<!ENTITY/i.test(text))
    throw new Error('Choose a simple GPX under 5 MB.');
  const doc = new DOMParser().parseFromString(text, 'application/xml');
  if (doc.querySelector('parsererror')) throw new Error('Could not read this GPX.');
  let nodes = [...doc.getElementsByTagNameNS('*', 'trkpt')];
  if (!nodes.length) nodes = [...doc.getElementsByTagNameNS('*', 'rtept')];
  if (nodes.length > 55000) throw new Error('Simplify this route to under 55,000 points.');
  const points = [];
  let prev = null,
    m = 0,
    flat = false;
  for (const n of nodes) {
    if (!n.hasAttribute('lat') || !n.hasAttribute('lon')) continue;
    const pt = [Number(n.getAttribute('lat')), Number(n.getAttribute('lon'))];
    if (!pt.every(Number.isFinite) || Math.abs(pt[0]) > 90 || Math.abs(pt[1]) > 180)
      throw new Error('Invalid map coordinates.');
    const ele = n.getElementsByTagNameNS('*', 'ele')[0];
    const altitude = ele ? Number(ele.textContent) : NaN;
    if (!Number.isFinite(altitude) || altitude > 8800 || altitude < -450) flat = true;
    const gap = prev ? segment(pt, prev) : 0;
    if (gap > 3000) throw new Error('The track has a gap over 3 km. Import one continuous route.');
    if (prev && gap < 5 && n !== nodes[nodes.length - 1]) continue;
    if (prev && gap < 0.5) continue;
    prev = pt;
    m += gap;
    points.push([m, altitude, ...pt]);
  }
  if (points.length < 2 || m < 100 || m > 600000)
    throw new Error('Choose a continuous route between 100 m and 600 km.');
  const filtered = points.map(([x, y, lat, lon], i) => {
    const slice = points.slice(Math.max(0, i - 2), i + 3);
    return [x, flat ? 0 : slice.reduce((sum, p) => sum + p[1], 0) / slice.length, lat, lon];
  });
  // The same track again is the same course, whatever its file is called.
  let hash = 0x811c9dc5;
  for (const c of JSON.stringify(filtered)) hash = Math.imul(hash ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return ownCourse({
    key: 'gpx-' + hash.toString(16),
    name: (doc.querySelector('trk > name, rte > name')?.textContent || name).trim().slice(0, 60),
    flat,
    points: filtered,
  });
}
// A course of the rider's own, just imported or kept by the browser (keepCourse in data.mjs).
export const ownCourse = (kept) =>
  course({
    ...kept,
    id: 'custom',
    subtitle: kept.flat ? 'GPX · Flat, elevation unavailable' : 'GPX · Smoothed elevation',
    description: 'Your own route with alpine scenery. Its coordinates stay in this browser.',
    source: 'Imported GPX',
  });
