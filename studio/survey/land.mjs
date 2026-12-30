/**
 * The ground. It comes in squares of 1, 4, 16 and 64 km that load round the rider: fine ones near by, coarse ones for
 * the mountains. A coarse square consists of sixteen parts, and a part makes way when the finer square on it is there.
 */
import * as THREE from '../vendor/three.module.js';
import { readHouses } from './houses.mjs';
import { load, mesh, picture, unpack, STEPS } from './squares.mjs';
import { readStones } from './stones.mjs';
import { readTrees } from './trees.mjs';
import { readVines } from './vines.mjs';
import { readWalls } from './walls.mjs';

const SIDE = { 1: 1000, 2: 4000, 3: 16000, 4: 64000 };
const REACH = { 1: 1000, 2: 7600, 3: 43000, 4: 175000 }; // squares nearer than this are loaded
const SHARP = { 1: 420, 2: 2600, 3: 15000, 4: 60000 }; // and nearer than this with their full picture
const RUNS = 24; // pieces of a fine square that are drawn or left out on their own

/** trees, houses, stones, vines, walls: what stands on the fine squares. plan: their picture from above, for the grass. touched(): called when something new stands there. */
export function createLand({ course, folder, look, scenes, renderer, low, trees, houses, stones, vines, walls, plan, touched }) {
  const squares = new Map();
  for (const [level, list] of Object.entries(course.squares))
    for (const [e, n] of list) {
      const side = SIDE[level];
      squares.set(`${level}-${e}-${n}`, {
        level: +level, e, n, side, name: `${level}-${e}-${n}`,
        left: e * side - course.east, top: course.north - (n + 1) * side, state: 'idle', size: 0, parts: [], far: Infinity,
      });
    }
  const waiting = []; // work to finish, one piece a frame
  let running = 0, dead = false, failed = null;

  const distance = (s, x, z) => Math.hypot(Math.max(s.left - x, 0, x - s.left - s.side), Math.max(s.top - z, 0, z - s.top - s.side));
  const wanted = (s) => {
    const full = 2048 >> (low ? 1 : 0);
    if (s.far < SHARP[s.level]) return full;
    return s.level > 2 && s.far > 1.7 * SHARP[s.level] ? full >> 2 : full >> 1;
  };

  function shape(s, data, info) {
    const { position, normal, index } = data;
    const flat = info.side / STEPS;
    const spots = new THREE.BufferAttribute(position, 4), lie = new THREE.BufferAttribute(normal, 4, true);
    const corners = new THREE.BufferAttribute(index, 1);
    const runs = s.level === 1 ? Array.from({ length: RUNS }, (_, i) => {
      const a = Math.floor((info.faces * i) / RUNS) * 3;
      return [a, Math.floor((info.faces * (i + 1)) / RUNS) * 3 - a];
    }) : info.groups;
    s.parts = runs.map(([start, count], i) => {
      if (!count) return null;
      const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
      for (let k = start; k < start + count; k++)
        for (let a = 0, p = 4 * index[k]; a < 3; a++) {
          const v = position[p + a];
          if (v < low[a]) low[a] = v;
          if (v > high[a]) high[a] = v;
        }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', spots);
      g.setAttribute('lie', lie);
      g.setIndex(corners);
      g.setDrawRange(start, count);
      const r = Math.hypot((high[0] - low[0]) * flat, (high[1] - low[1]) * info.unit, (high[2] - low[2]) * flat) / 2;
      g.boundingSphere = new THREE.Sphere(new THREE.Vector3(...low.map((v, a) => (v + high[a]) / 2)), r / Math.max(flat, info.unit));
      const m = new THREE.Mesh(g, s.material);
      m.position.set(s.left, info.base, s.top);
      m.scale.set(flat, info.unit, flat);
      m.updateMatrix();
      m.updateMatrixWorld(true);
      m.matrixAutoUpdate = false;
      m.name = `${s.name} ${i}`;
      m.userData = { start, count, low, high };
      return m;
    });
    s.info = info;
    s.data = data;
    s.cells = new Map();
  }

  async function open(s) {
    s.state = 'loading';
    running++;
    try {
      const file = await load(new URL(`${s.name}.bin`, folder));
      const size = wanted(s);
      const more = async (name, read) => file.has(name) && read(await unpack(file.block(name)));
      const [bytes, image, maps, wood, homes, rocks, rows, dry] = await Promise.all([
        unpack(file.block('mesh')), picture(file.block('photo'), size), look.prepare(file, unpack),
        more('trees', (b) => readTrees(b, file.header.trees, s.side)), more('houses', (b) => readHouses(b, file.header.homes)),
        more('stones', (b) => readStones(b, file.header.stones, s.side)), more('vines', (b) => readVines(b, file.header.vines, s.side)),
        more('walls', (b) => readWalls(b, file.header.walls)),
      ]);
      if (dead) return void image.close();
      s.file = file;
      waiting.push(() => {
        s.photo = photo(image, size);
        s.size = size;
        s.maps = maps;
        s.material = look.material(s.level, s.photo, maps, file.header);
        shape(s, mesh(bytes, file.header), file.header);
        s.state = 'ready';
        const home = s.level > 2 ? scenes.far : scenes.near;
        for (const part of s.parts) if (part) home.add(part);
        const place = { left: s.left, top: s.top, side: s.side, base: file.header.base };
        if (wood) trees.add(s.name, wood, place);
        if (homes) houses.add(s.name, homes, place);
        if (rocks) stones.add(s.name, rocks, place);
        if (rows) vines.add(s.name, rows, place);
        if (dry) walls.add(s.name, dry, place);
        if (wood || rocks) touched();
        if (plan && maps.kinds) {
          s.above = plan.material(s.photo, maps.kinds, s.side);
          s.plans = s.parts.filter(Boolean).map((part) => {
            const m = part.clone();
            m.material = s.above;
            m.matrixAutoUpdate = false;
            plan.scene.add(m);
            return m;
          });
          plan.touch();
        }
      });
    } catch (e) {
      s.state = 'missing';
      failed ||= e;
      console.warn('Landscape square missing', s.name, e);
    } finally {
      running--;
    }
  }

  function photo(image, size) {
    const t = new THREE.Texture(image);
    t.flipY = false;
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = low ? 4 : 8;
    t.needsUpdate = true;
    renderer.initTexture(t);
    image.close();
    void size;
    return t;
  }

  async function sharpen(s, size) {
    s.state = 'loading'; // it stays in view meanwhile
    running++;
    try {
      const image = await picture(s.file.block('photo'), size);
      if (dead) return void image.close();
      waiting.push(() => {
        const old = s.photo;
        s.photo = photo(image, size);
        s.size = size;
        s.material.uniforms.photo.value = s.photo;
        if (s.above) s.above.uniforms.photo.value = s.photo;
        old.dispose();
        s.state = 'ready';
      });
    } catch (e) {
      s.state = 'ready';
      s.size = size;
      console.warn('Landscape picture unreadable', s.name, e);
    } finally {
      running--;
    }
  }

  function drop(s) {
    for (const part of s.parts) {
      part?.removeFromParent();
      part?.geometry.dispose();
    }
    trees.drop(s.name);
    houses.drop(s.name);
    stones.drop(s.name);
    vines.drop(s.name);
    walls.drop(s.name);
    for (const m of s.plans || []) m.removeFromParent();
    s.above?.dispose();
    s.photo?.dispose();
    for (const map of Object.values(s.maps || {})) map.dispose();
    s.material?.dispose();
    Object.assign(s, { state: 'idle', parts: [], photo: null, maps: null, material: null, plans: null, above: null, data: null, file: null, cells: null, size: 0 });
  }

  const shown = (level, e, n) => {
    const s = squares.get(`${level}-${e}-${n}`);
    return !!s?.parts.length;
  };

  /** Load what is near the rider, let go of what is far behind. */
  function update(x, z, all = false) {
    for (let k = all ? Infinity : 1; k > 0 && waiting.length; k--) waiting.shift()();
    const next = [];
    for (const s of squares.values()) {
      s.far = distance(s, x, z);
      const near = s.far < REACH[s.level];
      if (s.state === 'idle' && near) next.push(s);
      else if (s.state === 'ready') {
        if (s.far > REACH[s.level] * 1.15 + 150) drop(s);
        else if (wanted(s) > s.size || (wanted(s) < s.size && s.far > SHARP[s.level] * 1.3)) next.push(s);
      }
    }
    next.sort((a, b) => a.far / a.side - b.far / b.side);
    while (next.length && running < (all ? 8 : 3)) {
      const s = next.shift();
      if (s.state === 'idle') open(s);
      else sharpen(s, wanted(s));
    }
    for (const s of squares.values()) {
      if (s.level === 1) continue;
      s.parts.forEach((part, i) => {
        if (part) part.visible = !shown(s.level - 1, s.e * 4 + (i % 4), s.n * 4 + 3 - (i >> 2));
      });
    }
    return next.length + running + waiting.length;
  }

  /** Everything that belongs round this spot, before the first picture. */
  async function settle(x, z) {
    while (!dead && update(x, z, true)) await new Promise((done) => setTimeout(done, 4));
    if (failed && ![...squares.values()].some((s) => s.level === 1 && s.parts.length)) throw failed;
  }

  // Triangles of a fine square that touch a cell of 25 m.
  function cell(s, i, j) {
    const key = i * 64 + j;
    let list = s.cells.get(key);
    if (list) return list;
    list = [];
    const { position: p, index } = s.data, size = (25 / s.side) * STEPS;
    const x0 = i * size, x1 = x0 + size, z0 = j * size, z1 = z0 + size;
    for (const part of s.parts) {
      const { start, count, low, high } = part.userData;
      if (low[0] > x1 || high[0] < x0 || low[2] > z1 || high[2] < z0) continue;
      for (let k = start; k < start + count; k += 3) {
        const a = 4 * index[k], b = 4 * index[k + 1], c = 4 * index[k + 2];
        if (Math.min(p[a], p[b], p[c]) > x1 || Math.max(p[a], p[b], p[c]) < x0) continue;
        if (Math.min(p[a + 2], p[b + 2], p[c + 2]) > z1 || Math.max(p[a + 2], p[b + 2], p[c + 2]) < z0) continue;
        list.push(a, b, c);
      }
    }
    s.cells.set(key, list);
    return list;
  }

  /** Height of the ground in metres, NaN where no fine square is loaded. */
  function heightAt(x, z) {
    const e = Math.floor((x + course.east) / 1000), n = Math.floor((course.north - z) / 1000);
    const s = squares.get(`1-${e}-${n}`);
    if (!s?.data) return NaN;
    const u = ((x - s.left) / s.side) * STEPS, v = ((z - s.top) / s.side) * STEPS;
    const p = s.data.position, list = cell(s, Math.min(39, Math.floor((x - s.left) / 25)), Math.min(39, Math.floor((z - s.top) / 25)));
    let best = NaN;
    for (let k = 0; k < list.length; k += 3) {
      const a = list[k], b = list[k + 1], c = list[k + 2];
      const x1 = p[b] - p[a], z1 = p[b + 2] - p[a + 2], x2 = p[c] - p[a], z2 = p[c + 2] - p[a + 2];
      const area = x1 * z2 - z1 * x2;
      if (!area) continue; // a skirt
      const s1 = ((u - p[a]) * z2 - (v - p[a + 2]) * x2) / area, s2 = (x1 * (v - p[a + 2]) - z1 * (u - p[a])) / area;
      if (s1 < -1e-6 || s2 < -1e-6 || s1 + s2 > 1.000002) continue;
      const y = p[a + 1] + s1 * (p[b + 1] - p[a + 1]) + s2 * (p[c + 1] - p[a + 1]);
      if (!(y < best)) best = y;
    }
    return s.info.base + best * s.info.unit;
  }

  /** What the ground is made of, as a number of KINDS. -1 where no fine square is loaded. */
  function kindAt(x, z) {
    const s = squares.get(`1-${Math.floor((x + course.east) / 1000)}-${Math.floor((course.north - z) / 1000)}`), map = s?.maps?.kinds?.image;
    if (!map || !s.parts.length) return -1;
    const at = (v) => Math.min(map.width - 1, Math.max(0, Math.floor((v / s.side) * map.width)));
    return map.data[at(z - s.top) * map.width + at(x - s.left)] & 31;
  }

  return {
    update, settle, heightAt, kindAt, squares,
    dispose() {
      dead = true;
      waiting.length = 0;
      for (const s of squares.values()) drop(s);
    },
  };
}
