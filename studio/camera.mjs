/**
 * Ride cameras. The scenery says where the rider is; this module says where
 * the camera goes. Plain arithmetic on {x,y,z} objects, so it runs in tests
 * and in both landscape engines. Units are metres, +Y up.
 */

export const views = [
  { id: 'follow', label: 'Behind', key: '1' },
  { id: 'first', label: 'Rider’s eyes', key: '2' },
  { id: 'side', label: 'Side', key: '3' },
  { id: 'front', label: 'Front', key: '4' },
  { id: 'drone', label: 'Drone', key: '5' },
];
export const defaultView = 'follow';
export const viewIds = views.map((v) => v.id);
export const normalView = (id) => (viewIds.includes(id) ? id : defaultView);
export const nextView = (id) => viewIds[(viewIds.indexOf(normalView(id)) + 1) % viewIds.length];
export const viewForKey = (key) => views.find((v) => v.key === key)?.id ?? null;
export const viewLabel = (id) => views.find((v) => v.id === normalView(id)).label;

const { sin, cos, exp, hypot, atan2, min, max, PI } = Math;
const clamp = (x, lo, hi) => min(max(x, lo), hi);
const lerp = (a, b, t) => a + (b - a) * t;
const ease = (t) => t * t * (3 - 2 * t);
const wrap = (a) => ((a + PI) % (2 * PI) + 2 * PI) % (2 * PI) - PI; // the short way round

function mixPose(a, b, t) {
  return {
    position: { x: lerp(a.position.x, b.position.x, t), y: lerp(a.position.y, b.position.y, t), z: lerp(a.position.z, b.position.z, t) },
    target: { x: lerp(a.target.x, b.target.x, t), y: lerp(a.target.y, b.target.y, t), z: lerp(a.target.z, b.target.z, t) },
    roll: lerp(a.roll || 0, b.roll || 0, t),
  };
}

/**
 * One camera rig per scene.
 *
 * place(view, rider, eye, options) returns {position, target, roll}.
 *   rider: {x,y,z} road contact point, heading {x,z} unit horizontal direction
 *   eye:   the first-person pose the scene already computes {position, target, roll}
 *   options.dt seconds since the last frame, options.reduced (Reduce Motion),
 *   options.floor(x,z) ground height or NaN, options.aspect width/height,
 *   options.clear(a,b) how much of the way from a to b is free of buildings, 0..1,
 *   options.road(m) {x,z} of the rider's line m metres further on, options.speed m/s.
 */
export function createRig() {
  let smooth = null; // smoothed horizontal heading angle
  let lead = null, soar = null; // the drone's own heading, smoothed twice
  let last = null; // last rider position, to detect seeks and lap wraps
  let current = null, previous = null, blend = 1;
  let side = -1, sideHold = 0;
  let reach = 1; // how far out the camera is, 1 being its usual place

  function heading(rider, dt, { reduced, road, speed }) {
    const target = atan2(rider.heading.x, -rider.heading.z);
    const moved = last ? hypot(rider.x - last.x, rider.z - last.z) : Infinity;
    const jumped = moved > 40;
    // The drone sees a bend long before the rider is in it, so it looks up the road and turns early. Turning with the
    // rider, it would swing round late and lose the road at sharp corners.
    const on = road?.(9 + 0.8 * (speed || 0));
    const way = on && hypot(on.x - rider.x, on.z - rider.z) > 0.5 ? atan2(on.x - rider.x, rider.z - on.z) : target;
    if (smooth == null || jumped) {
      smooth = target;
      lead = soar = way;
    } else {
      // A short lag swings the chase camera round bends like a following
      // motorbike. Reduce Motion keeps the same path, only a little tighter.
      smooth += wrap(target - smooth) * (1 - exp(-dt / (reduced ? 0.22 : 0.42)));
      const step = 1 - exp(-dt / (reduced ? 0.2 : 0.35));
      lead += wrap(way - lead) * step;
      soar += wrap(lead - soar) * step;
    }
    last = { x: rider.x, z: rider.z };
    return { jumped, moved };
  }

  function lift(p, floor, clearance) {
    if (!floor) return p;
    const g = floor(p.x, p.z);
    if (Number.isFinite(g) && p.y < g + clearance) p.y = g + clearance;
    return p;
  }

  function pose(view, rider, eye, options) {
    const angle = view === 'drone' ? soar : smooth;
    const fx = sin(angle), fz = -cos(angle); // forward
    const rx = cos(angle), rz = sin(angle); // right
    const at = (ahead, right, upward) => ({
      x: rider.x + fx * ahead + rx * right,
      y: rider.y + upward,
      z: rider.z + fz * ahead + rz * right,
    });
    const floor = options.floor;
    // Tall phone screens need a wider frame round the rider.
    const portrait = clamp((1.3 - (options.aspect || 1.6)) / 0.75, 0, 1);
    switch (view) {
      case 'follow': {
        const back = 4.1 + 1.6 * portrait;
        const position = lift(at(-back, 0, 1.72 + 0.5 * portrait), floor, 0.9);
        // Aim past and below the rider, so the rider rides above the ride
        // panels and the road ahead fills the frame.
        return { position, target: at(3, 0, 0.55), roll: 0 };
      }
      case 'side': {
        // Stand in the other lane, looking across at the rider. Posts and
        // railings line the verge, so only switch sides for a wall.
        const distance = 3.4 + 0.6 * portrait;
        if (floor && sideHold <= 0) {
          const left = floor(rider.x - rx * distance, rider.z - rz * distance);
          const right = floor(rider.x + rx * distance, rider.z + rz * distance);
          const wall = Number.isFinite(left) && left > rider.y + 0.7;
          const pick = wall && !(Number.isFinite(right) && right > left) ? 1 : -1;
          if (pick !== side) {
            side = pick;
            sideHold = 3;
          }
        }
        const position = lift(at(0.25, side * distance, 1.2), floor, 0.7);
        return { position, target: at(0.05, 0, 0.8), roll: 0 };
      }
      case 'front': {
        const position = lift(at(5.4 + portrait, 0.15, 1.4), floor, 0.8);
        return { position, target: at(0, 0, 0.98), roll: 0 };
      }
      case 'drone': {
        const position = lift(at(-9.5 - 2 * portrait, 0, 8.2 + 2 * portrait), floor, 4);
        return { position, target: at(4.5, 0, 0.4), roll: 0 };
      }
      default:
        return eye;
    }
  }

  // On a tall phone the ride panels cover the lower third. Tilt the chase
  // views down so the rider sits higher, in the open part of the screen.
  function raise(view, shot, options) {
    const portrait = clamp((1.3 - (options.aspect || 1.6)) / 0.75, 0, 1);
    if (view === 'first' || !portrait || !options.fov) return shot;
    const tilt = atan2(2 * 0.15 * portrait * Math.tan((options.fov * PI) / 360), 1);
    const dx = shot.target.x - shot.position.x, dy = shot.target.y - shot.position.y, dz = shot.target.z - shot.position.z;
    const flat = hypot(dx, dz), pitch = atan2(dy, flat) - tilt;
    const length = hypot(flat, dy), k = (length * cos(pitch)) / (flat || 1);
    return {
      ...shot,
      target: { x: shot.position.x + dx * k, y: shot.position.y + length * sin(pitch), z: shot.position.z + dz * k },
    };
  }

  // Where a house or a bridge comes between the rider and the camera, the camera moves in towards the rider. It looks
  // 4 m up the road and moves in over that distance, never stays behind a wall, and goes back once the way is free.
  function dodge(view, shot, rider, moved, { clear, reduced }) {
    if (!clear || view === 'first') {
      reach = 1;
      return shot;
    }
    const free = (ahead) => {
      const x = rider.heading.x * ahead, z = rider.heading.z * ahead, at = shot.position;
      return clear({ x: rider.x + x, y: rider.y + 1.3, z: rider.z + z }, { x: at.x + x, y: at.y, z: at.z + z });
    };
    const now = free(0), soon = min(now, free(4)), goal = soon < 1 ? min(reach, soon) : 1;
    reach = max(0.25, min(now, reduced ? soon : reach + clamp(goal - reach, -0.2 * moved, 0.07 * moved)));
    if (reach >= 1) return shot;
    const { x, y, z } = shot.position;
    return { ...shot, position: { x: lerp(rider.x, x, reach), y: lerp(rider.y + 1.3, y, reach), z: lerp(rider.z, z, reach) } };
  }

  return {
    place(view, rider, eye, options = {}) {
      const dt = clamp(options.dt || 0, 0, 0.1);
      const { jumped, moved } = heading(rider, dt, options);
      sideHold -= dt;
      if (view !== current) {
        // Reduce Motion and the first frame cut; everything else swoops.
        previous = current;
        current = view;
        blend = options.reduced || previous == null ? 1 : 0;
      }
      if (jumped || options.reduced) blend = 1;
      const next = raise(view, pose(view, rider, eye, options), options);
      if (blend >= 1) return dodge(view, next, rider, moved, options);
      blend = min(1, blend + dt / 0.75);
      const from = raise(previous, pose(previous, rider, eye, options), options);
      return dodge(view, mixPose(from, next, ease(blend)), rider, moved, options);
    },
    get view() {
      return current;
    },
    // Whether a view looks back down the road, which needs terrain behind.
    looksBack: (view) => view === 'front',
    reset() {
      smooth = lead = soar = last = current = previous = null;
      blend = reach = 1;
    },
  };
}

// Signed curvature from three points along the road (1/m, positive to the right).
export function turnRate(a, b, c) {
  const h1 = atan2(b.x - a.x, -(b.z - a.z));
  const h2 = atan2(c.x - b.x, -(c.z - b.z));
  const s = hypot(b.x - a.x, b.z - a.z) + hypot(c.x - b.x, c.z - b.z);
  return s > 1e-3 ? (2 * wrap(h2 - h1)) / s : 0;
}
