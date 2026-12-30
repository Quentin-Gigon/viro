/**
 * Where on the road the rider rides: near the right edge, as one does, and so in the cycle lane where there is one.
 * And how far something beside the road is from it.
 */
const KEEP = 0.95; // metres from the edge
const MOST = 5.2;  // from the middle, however wide the road is
const TURN = 1.46; // where a turn begins and ends, see field/geometry.mjs

/**
 * track: 7 numbers for each node of the road, the 5th and 6th being the metres to its left and right edge.
 * Gives beside(d, way): metres to the right of the road's middle for a rider at d who goes along (1) or back (-1).
 */
export function createLane(track, nodes, length) {
  const step = length / (nodes - 1), soft = Math.round(18 / step), reach = 2 * soft + 2;
  const lines = [5, 4].map((side) => {
    // The road widens at junctions, bus stops and lay-bys. The rider goes straight on there.
    const least = new Float32Array(nodes), queue = [];
    let head = 0;
    for (let i = 0; i < nodes + reach; i++) {
      if (i < nodes) {
        while (queue.length > head && track[7 * queue[queue.length - 1] + side] >= track[7 * i + side]) queue.pop();
        queue.push(i);
      }
      const at = i - reach;
      if (at < 0) continue;
      while (queue[head] < at - reach) head++;
      const half = track[7 * queue[head] + side];
      least[at] = Math.min(MOST, Math.max(half * 0.4, half - KEEP));
    }
    // Evened out twice with a sliding mean: no kinks to the left or right.
    let line = least;
    for (let k = 0; k < 2; k++) {
      const sum = new Float64Array(nodes + 1), next = new Float32Array(nodes);
      for (let i = 0; i < nodes; i++) sum[i + 1] = sum[i] + line[i];
      for (let i = 0; i < nodes; i++) {
        const w = Math.min(soft, i, nodes - 1 - i);
        next[i] = (sum[i + w + 1] - sum[i - w]) / (2 * w + 1);
      }
      line = next;
    }
    // Where the rider may turn round, the lane leads into the turn.
    for (let i = 0; i < nodes; i++) {
      const t = Math.min(1, Math.max(0, (Math.min(i, nodes - 1 - i) * step - 15) / 35)), ease = t * t * (3 - 2 * t);
      line[i] = Math.min(TURN, line[i]) * (1 - ease) + line[i] * ease;
    }
    return line;
  });
  return (d, way = 1) => {
    const line = lines[way < 0 ? 1 : 0], u = Math.min(nodes - 1, Math.max(0, d / step)), i = Math.min(nodes - 2, Math.floor(u));
    return line[i] + (line[i + 1] - line[i]) * (u - i);
  };
}

/**
 * Gives verge(x, z, d): the nearest place of the road to something beside it, looked for round d metres along the course.
 * x and z point there, edge says how many metres it is to the asphalt, y how high the road is. Without d it looks at
 * every part of the course within 40 m, because a course can pass the same place twice.
 */
export function createVerge(track, nodes, length) {
  const step = length / (nodes - 1), reach = Math.round(130 / step), every = 3, side = 40, cells = new Map();
  for (let i = 0; i < nodes; i += every) {
    const key = `${Math.floor(track[7 * i] / side)},${Math.floor(track[7 * i + 2] / side)}`;
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push(i);
  }
  /** The nearest of some nodes in a row, and how far its asphalt is. */
  function nearest(x, z, row) {
    let best = Infinity, at = 0;
    const look = (i) => {
      const dx = track[7 * i] - x, dz = track[7 * i + 2] - z, far = dx * dx + dz * dz;
      if (far < best) [best, at] = [far, i];
    };
    for (const i of row) look(i);
    for (let i = Math.max(0, at - 2), last = Math.min(nodes - 1, at + 2); i <= last; i++) look(i);
    const o = 7 * at, p = 7 * Math.min(nodes - 1, at + 1), q = 7 * Math.max(0, at - 1), away = Math.sqrt(best) || 1e-6;
    const dx = track[o] - x, dz = track[o + 2] - z;
    // The way to the right of the road is (-z, x) of the way along it.
    const right = -dx * -(track[p + 2] - track[q + 2]) - dz * (track[p] - track[q]) > 0;
    return { x: dx / away, z: dz / away, edge: away - track[o + (right ? 5 : 4)], y: track[o + 1] };
  }
  return (x, z, d) => {
    const row = [];
    if (d !== undefined) {
      const middle = Math.round(d / step);
      for (let i = Math.max(0, middle - reach); i <= Math.min(nodes - 1, middle + reach); i += every) row.push(i);
      return nearest(x, z, row);
    }
    const a = Math.floor(x / side), b = Math.floor(z / side);
    for (let u = a - 1; u <= a + 1; u++) for (let v = b - 1; v <= b + 1; v++) row.push(...(cells.get(`${u},${v}`) ?? []));
    row.sort((p, q) => p - q);
    let found = { x: 0, z: 0, edge: Infinity, y: 0 };
    for (let i = 0, from = 0; i < row.length; i++) {
      if (i + 1 < row.length && (row[i + 1] - row[i]) * step < side) continue;
      const pass = nearest(x, z, row.slice(from, i + 1));
      if (pass.edge < found.edge) found = pass;
      from = i + 1;
    }
    return found;
  };
}
