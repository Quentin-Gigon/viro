import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { course } from '../studio/routes.mjs';
import { load, mesh, open, reader, unpack, STEPS } from '../studio/survey/squares.mjs';
import { createLane, createVerge } from '../studio/survey/lane.mjs';
import { loadRoad } from '../studio/survey/road.mjs';
import { loadThings } from '../studio/survey/things.mjs';
import { readHouses } from '../studio/survey/houses.mjs';
import { readStones } from '../studio/survey/stones.mjs';
import { KINDS } from '../studio/survey/ground.mjs';
import { strew } from '../studio/survey/lava.mjs';
import { createPace } from '../studio/survey/pace.mjs';
import { readShape, readTrees } from '../studio/survey/trees.mjs';
import { readVines } from '../studio/survey/vines.mjs';
import { readWalls } from '../studio/survey/walls.mjs';

const at = (path) => new URL('../studio/' + path, import.meta.url);
const json = (path) => JSON.parse(readFileSync(at(path), 'utf8'));
const built = readdirSync(at('survey/')).filter((id) => existsSync(at(`survey/${id}/course.json`)));
const mapped = readdirSync(at('routes/')).filter((name) => name.endsWith('.json')).map((name) => name.slice(0, -5));
const SIDE = { 1: 1000, 2: 4000, 3: 16000, 4: 64000 };

// Pictures are for the browser.
globalThis.createImageBitmap = async () => ({ width: 1, height: 1, close() {} });

test('every course on real roads has its aerial map, as large as the box the route is drawn in', () => {
  assert.ok(mapped.length >= 9);
  for (const id of mapped) {
    const map = readFileSync(at(`art/map-${id}.webp`));
    assert.equal(map.toString('latin1', 0, 4) + map.toString('latin1', 8, 16), 'RIFFWEBPVP8 ', id);
    assert.deepEqual([map.readUInt16LE(26) & 0x3fff, map.readUInt16LE(28) & 0x3fff], [960, 560], id);
    assert.ok(map.length < 150000, `the map of ${id} has ${map.length} bytes`);
  }
});

for (const id of built) {
  const info = json(`survey/${id}/course.json`), route = course(json(`routes/${id}.json`));

  test(`${id}: the landscape fits the course, and no file is missing or left over`, () => {
    assert.equal(info.format, 1);
    assert.equal(info.id, id);
    assert.ok(Math.abs(info.length - route.length) < 0.5);
    assert.ok(Math.abs(Math.hypot(...info.sun) - 1) < 1e-3 && info.sun[1] > 0.6);
    const listed = Object.entries(info.squares).flatMap(([level, list]) => list.map(([e, n]) => `${level}-${e}-${n}.bin`));
    const files = readdirSync(at(`survey/${id}/`)).filter((name) => /^\d/.test(name));
    assert.deepEqual(files.sort(), listed.sort());
  });

  test(`${id}: the road follows the course, up and down as well`, async () => {
    const { track, lines, kind } = await loadRoad(at(`survey/${id}/road.bin`), info.nodes);
    let far = 0, wide = [Infinity, 0], off = 0;
    for (let i = 0; i < info.nodes; i++) {
      const [x, y, z, , left, right] = track.subarray(7 * i, 7 * i + 7), d = (i / (info.nodes - 1)) * route.length;
      if (i) far = Math.max(far, Math.hypot(x - track[7 * i - 7], z - track[7 * i - 5]));
      wide = [Math.min(wide[0], left, right), Math.max(wide[1], left, right)];
      const k = route.points.findIndex((p) => p[0] >= d), [a, b] = [route.points[Math.max(0, k - 1)], route.points[Math.max(0, k)]];
      off = Math.max(off, Math.abs(a[1] + (b[1] - a[1]) * Math.min(1, (d - a[0]) / Math.max(1e-6, b[0] - a[0])) - y));
    }
    assert.ok(far < 2, `a step of ${far} m`);
    // The widest are the lake road below Lavaux with its two cycle lanes, and junctions in Meiringen and on Lake Biel.
    assert.ok(wide[0] >= 0.7 && wide[1] < 9, `half as wide as ${wide} m`);
    assert.ok(off < 6, `${off} m higher or lower than the course says`);
    assert.ok(Math.abs(kind.length - info.length) < 2);
    for (const line of lines) assert.ok(line.from >= 0 && line.to <= info.length + 1 && line.spots.every(Number.isFinite));
  });

  test(`${id}: the rider stays on the asphalt and never swerves`, async () => {
    const { track } = await loadRoad(at(`survey/${id}/road.bin`), info.nodes), step = info.length / (info.nodes - 1);
    const beside = createLane(track, info.nodes, info.length);
    for (const [way, side] of [[1, 5], [-1, 4]]) {
      let last = beside(0, way);
      assert.ok(last <= 1.46 + 1e-6, 'a turn begins beside the middle');
      for (let i = 0; i < info.nodes; i++) {
        const line = beside(i * step, way), half = track[7 * i + side];
        assert.ok(line >= 0.3 && line <= half - 0.35, `${line} m from the middle of ${half} m at ${i * step}`);
        assert.ok(Math.abs(line - last) < 0.09 * step, `${line - last} m aside at ${i * step}`);
        last = line;
      }
    }
  });

  test(`${id}: what stands along the road can be read`, async () => {
    const { lines, spots } = await loadThings(at(`survey/${id}/things.bin`));
    assert.ok(lines.every((l) => l.points.length >= 6 && l.points.every(Number.isFinite)));
    assert.ok(spots.every((s) => s.kind && Number.isFinite(s.x + s.y + s.z)));
  });

  test(`${id}: every square can be read, and all that stands on it stands inside`, async () => {
    for (const [level, list] of Object.entries(info.squares))
      for (const [n, [e, north]] of list.entries()) {
        // A few of each level are enough, from all over the course.
        if (n % Math.ceil(list.length / 6)) continue;
        const { header, block, has } = await load(at(`survey/${id}/${level}-${e}-${north}.bin`));
        const side = SIDE[level];
        assert.deepEqual([header.level, header.side, header.east, header.north], [+level, side, e * side, (north + 1) * side]);
        const { position, index } = mesh(await unpack(block('mesh')), header);
        assert.ok(position.length === 4 * header.points && index.length === 3 * header.faces && index.every((i) => i < header.points));
        for (let i = 0; i < position.length; i += 4) assert.ok(position[i] <= STEPS && position[i + 2] <= STEPS);
        for (const name of ['photo', ...(level === '1' ? ['bare', 'kinds'] : []), 'full', 'sky']) assert.ok(has(name), name);
        const inside = (x, z, over = 1) => assert.ok(Math.max(-x, -z, x - side, z - side) <= over);
        if (has('trees')) {
          const { count, spot } = readTrees(await unpack(block('trees')), header.trees, side);
          for (let i = 0; i < count; i++) inside(spot[4 * i], spot[4 * i + 2]);
        }
        if (has('houses')) assert.equal(readHouses(await unpack(block('houses')), header.homes).list.length, header.homes.houses);
        if (has('stones')) readStones(await unpack(block('stones')), header.stones, side);
        if (has('vines')) for (const { x, z, dx, dz, tall } of readVines(await unpack(block('vines')), header.vines, side)) {
          inside(x + dx / 2, z + dz / 2);
          assert.ok(Math.hypot(dx, dz) < 6.1 && tall > 1 && tall < 2);
        }
        if (has('walls')) {
          const { x, z, first } = readWalls(await unpack(block('walls')), header.walls);
          assert.equal(first.at(-1), header.walls.points);
          for (let i = 0; i < x.length; i++) inside(x[i], z[i], 15); // the last stretch of a wall reaches into the next square
        }
      }
  });
}

for (const library of ['plants', 'island'].filter((name) => existsSync(at(`survey/${name}.bin`))))
  test(`${library}: every plant that is made of triangles can be read, and stands on the ground`, async () => {
    const file = await load(at(`survey/${library}.bin`)), { plants, skins = 0 } = file.header;
    for (const { name, mesh: sizes } of plants.filter((p) => p.mesh))
      for (const [k, which] of ['near', 'far'].slice(0, sizes.length).entries()) { // low bushes have only one shape
        const { geometry } = readShape(await unpack(file.block(`${which}-${name}`)), sizes[k]);
        const p = geometry.attributes.position, card = geometry.attributes.card;
        assert.deepEqual([p.count, geometry.index.count], [sizes[k][0], 3 * sizes[k][1]], name);
        let low = Infinity, high = 0;
        for (let i = 0; i < p.count; i++) {
          low = Math.min(low, p.getY(i));
          high = Math.max(high, p.getY(i), Math.hypot(p.getX(i), p.getZ(i)));
          assert.ok(card.getZ(i) < skins, name);
        }
        assert.ok(low < 0.35 && low > -1 && high > 0.2 && high < 14, `${name} ${which}: from ${low} to ${high} m`);
        assert.ok(geometry.index.array.every((i) => i < p.count), name);
      }
  });

test('blocks of lava lie on lava, never on the road, and in the same places on every ride', () => {
  // A road of 8 m crosses the lava, with bare earth on one side of it.
  const kindAt = (x) => (Math.abs(x) < 4 ? KINDS.paved : x > 20 ? KINDS.soil : KINDS.lava), heightAt = (x, z) => 0.1 * x - 0.05 * z;
  const rows = [];
  for (let a = -5; a < 5; a++) for (let b = -5; b < 5; b++) rows.push(...strew(a, b, kindAt, heightAt));
  let lava = 0, soil = 0;
  for (let i = 0; i < rows.length; i += 13) {
    const [x, y, z, , wide, high, deep] = rows.slice(i, i + 13);
    if (x > 20) soil++;
    else lava++;
    assert.ok(Math.abs(x) >= 4 && Number.isFinite(y) && y < heightAt(x, z) && y + high > heightAt(x, z));
    assert.ok(Math.max(wide, deep) < 0.3 * 1.5 + 0.01 || Math.abs(x) - Math.max(wide, deep) > 3.4, `a block of ${wide} m at ${x} m`);
  }
  assert.ok(lava > 2000 && soil > 20 && lava > 8 * soil, `${lava} on lava, ${soil} on earth`);
  assert.deepEqual(strew(3, -4, kindAt, heightAt), strew(3, -4, kindAt, heightAt));
  assert.equal(strew(9, 9, () => -1, heightAt).length, 0);
});

test('a place beside the road knows every part of the course that passes it', () => {
  // 2 km north, 30 m to the east, and 2 km back. The road reaches 3 m to its left and 5 m to its right.
  const nodes = 2016, step = 2, track = new Float32Array(7 * nodes);
  for (let i = 0; i < nodes; i++) {
    const d = i * step, back = d > 2030, across = d > 2000 && !back;
    track.set([back ? 30 : across ? d - 2000 : 0, back ? 200 : 100, back ? -(4030 - d) : across ? -2000 : -d, 0, 3, 5, 0], 7 * i);
  }
  const verge = createVerge(track, nodes, (nodes - 1) * step), close = (a, b) => assert.ok(Math.abs(a - b) < 0.2, `${a}, not ${b}`);
  // On the way out it is 24 m to the right of the road, on the way back 6 m to the right.
  close(verge(24, -1000, 1000).edge, 19);
  close(verge(24, -1000, 3030).edge, 1);
  close(verge(24, -1000).edge, 1);
  close(verge(-7, -1000).edge, 4);
  close(verge(24, -1000).x, 1);
  assert.equal(verge(24, -1000).y, 200);
  assert.equal(verge(900, -1000).edge, Infinity);
});

test('a slow device gets fewer pixels, and only where that makes it faster', () => {
  // A picture takes some time for its pixels and some for the rest, and is shown when the screen is next refreshed.
  const ride = (seconds, { pixels, rest = 0.004, least = 1 / 60 }, pace = createPace()) => {
    let share = 1, dt = 1 / 60, changes = 0;
    for (let t = 0; t < seconds; t += dt) {
      dt = Math.max(least, Math.ceil((pixels * share * share + rest) * 60 - 1e-6) / 60);
      const next = pace(Math.min(0.1, dt));
      changes += next !== share;
      share = next;
    }
    return { share, changes, rate: 1 / dt, pace };
  };
  assert.deepEqual([ride(120, { pixels: 0.008 }).share, ride(120, { pixels: 0.008 }).changes], [1, 0]);
  const half = ride(60, { pixels: 0.024 });
  assert.ok(half.share < 0.8 && half.share >= 0.5 && half.rate > 59, `share ${half.share} at ${half.rate}`);
  const old = ride(60, { pixels: 0.18, rest: 0.006 });
  assert.ok(old.share === 0.5 && old.rate > 14, `share ${old.share} at ${old.rate}`);
  // A power saver that shows 30 pictures a second, and a processor that takes its time.
  assert.equal(ride(60, { pixels: 0.006, least: 1 / 30 }).share, 1);
  assert.equal(ride(60, { pixels: 0.006, rest: 0.042 }).share, 1);
  // The power saver may come on in the middle of a ride.
  const { pace } = ride(60, { pixels: 0.006 });
  assert.equal(ride(60, { pixels: 0.006, least: 1 / 30 }, pace).share, 1);
  // New land arrives now and then.
  const hiccups = createPace();
  for (let i = 0; i < 6000; i++) assert.equal(hiccups(i % 50 < 2 ? 0.1 : 1 / 60), 1);
});

test('a landscape file that was cut short is refused', () => {
  const header = new TextEncoder().encode('{"blocks":{"photo":[0,16]}}   ').slice(0, 28);
  const file = new Uint8Array(8 + 28 + 16);
  file.set([0x56, 0x53, 0x51, 0x31, 28]);
  file.set(header, 8);
  assert.equal(open(file.buffer).block('photo').length, 16);
  assert.throws(() => open(file.buffer.slice(0, 40)).block('photo'), /cut short: photo/);
  assert.throws(() => open(file.buffer.slice(0, 20)), /Invalid landscape header/);
  assert.throws(() => open(new ArrayBuffer(64)), /Not a landscape file/);
});

test('numbers are read back as they were stored: steps up and down, low bytes first', () => {
  // 5, 3, 300: steps of 5, -2 and 297, folded to 10, 3 and 594.
  const read = reader(new Uint8Array([10, 3, 594 & 255, 0, 0, 594 >> 8, 7]));
  assert.deepEqual([...read.column(3, 2)], [5, 3, 300]);
  assert.deepEqual([...read.bytes(1)], [7]);
  assert.equal(read.left(), 0);
});

test('a row of vines is cut into pieces that join, with posts only at its two ends', () => {
  const side = 1000, unit = 65535 / side, fold = (v) => (v < 0 ? -2 * v - 1 : 2 * v);
  const three = (v) => [fold(v) & 255, (fold(v) >> 8) & 255, (fold(v) >> 16) & 255];
  // One row of two stretches: 12 m to the east, then 8 m to the south. Three bytes a number, all low bytes first.
  const columns = [[100, 112], [50, 50], [12, 0], [0, 8]].map((c) => c.map((v) => Math.round(v * unit)));
  const steps = columns.map(([a, b]) => [three(a), three(b - a)]).flatMap((pair) => [0, 1, 2].flatMap((k) => pair.map((v) => v[k])));
  const bytes = new Uint8Array([...steps, 70, 80, 1, 2, 128, 128, 120, 120, 140, 140]);
  const rows = readVines(bytes, 2, side);
  assert.deepEqual(rows.map((p) => +Math.hypot(p.dx, p.dz).toFixed(1)), [4, 4, 4, 4, 4]);
  assert.deepEqual(rows.map((p) => [p.first, p.last]).filter(([a, b]) => a || b), [[true, false], [false, true]]);
  for (let k = 1; k < rows.length; k++) assert.ok(Math.abs(rows[k - 1].x + rows[k - 1].dx - rows[k].x) < 0.02 && Math.abs(rows[k - 1].z + rows[k - 1].dz - rows[k].z) < 0.02);
  assert.ok(Math.abs(rows[0].tall - 1.4) < 1e-6 && Math.abs(rows.at(-1).tall - 1.6) < 1e-6);
  assert.throws(() => readVines(new Uint8Array(bytes.length + 1), 2, side), /Invalid list of vine rows/);
});
