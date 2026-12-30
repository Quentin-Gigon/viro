/**
 * Loose blocks on the lava of Lanzarote, and a few stones on ash and bare earth. The map says where the lava lies and the
 * photo what colour it has. Where each block lies is made up, but it stays the same on every ride.
 */
import * as THREE from '../vendor/three.module.js';
import { KINDS } from './ground.mjs';
import { cut, stoneFragment, stoneVertex } from './stones.mjs';

const TILE = 8;
// Blocks per square metre, their half width from and to, and their colour in linear light.
const STREWN = {
  [KINDS.lava]: [0.95, 0.10, 0.72, [0.064, 0.059, 0.056]],
  [KINDS.ash]: [0.07, 0.03, 0.15, [0.052, 0.049, 0.047]],
  [KINDS.soil]: [0.06, 0.03, 0.17, [0.170, 0.128, 0.095]],
  [KINDS.pasture]: [0.05, 0.03, 0.15, [0.170, 0.135, 0.105]],
};
const DENSEST = 0.95;

function random(seed) {
  let s = Math.imul(seed ^ 0x5bd1e995, 2654435761) >>> 0;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0), s / 4294967296);
}

/** The blocks of one tile: [x, y, z, turn, wide, high, deep, lean x, lean z, r, g, b, own] in a row for each.
 * clearAt: how many metres a place is from the asphalt. The kinds of ground are too coarse for the edge of a road. */
export function strew(a, b, kindAt, heightAt, clearAt = () => Infinity) {
  const rand = random(Math.imul(a, 73856093) ^ Math.imul(b, 19349663)), rows = [], beside = clearAt((a + 0.5) * TILE, (b + 0.5) * TILE) < TILE;
  for (let k = 0; k < TILE * TILE * DENSEST; k++) {
    const x = (a + rand()) * TILE, z = (b + rand()) * TILE, dice = [rand(), rand(), rand(), rand(), rand(), rand()];
    const how = STREWN[kindAt(x, z)];
    if (!how || dice[0] * DENSEST > how[0]) continue;
    const [, from, to, colour] = how, size = from + (to - from) * dice[1] ** 3.2;
    // A large block does not stick out into what is no lava.
    if (size > 0.3 && [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([u, v]) => kindAt(x + 1.5 * size * u, z + 1.5 * size * v) !== KINDS.lava)) continue;
    // Whoever built the road took the large ones away.
    if (beside && clearAt(x, z) < (size > 0.25 ? 1 : 0.1) + 1.6 * size) continue;
    const y = heightAt(x, z);
    if (!Number.isFinite(y)) continue;
    const tone = 0.72 + 0.62 * dice[2], red = 1 + 0.16 * (dice[5] - 0.4);
    rows.push(x, y - 0.12 * size, z, dice[3] * Math.PI, size * (1 + 0.5 * dice[4]), size * (0.55 + 0.6 * dice[5]), size, (dice[2] - 0.5) * 0.9, (dice[4] - 0.5) * 0.9,
      Math.sqrt(colour[0] * tone * red), Math.sqrt(colour[1] * tone), Math.sqrt((colour[2] * tone) / red), dice[5]);
  }
  return rows;
}

const COLUMNS = 13;

export function createLava({ scene, casters, uniforms, matter, low, kindAt, heightAt, verge }) {
  const reach = low ? 20 : 50, shapes = low ? 3 : 6, most = low ? 400 : 1500;
  const own = { ...uniforms, ...matter.uniforms, rim: { value: reach } };
  const material = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: own, vertexShader: stoneVertex, fragmentShader: stoneFragment(matter), defines: { DRY: 1, RIM: 1 } });
  const plain = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { rim: own.rim }, vertexShader: stoneVertex, fragmentShader: 'precision highp float;out vec4 colour;void main(){colour=vec4(1.);}', defines: { RIM: 1 } });
  const groups = Array.from({ length: shapes }, (_, k) => {
    const geometry = new THREE.InstancedBufferGeometry().copy(cut(71 + k, 8 + k, false));
    const made = { spot: new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4), size: new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4), lean: new THREE.InstancedBufferAttribute(new Float32Array(2 * most), 2), hue: new THREE.InstancedBufferAttribute(new Uint8ClampedArray(4 * most), 4, true) };
    for (const [name, a] of Object.entries(made)) {
      a.setUsage(THREE.DynamicDrawUsage);
      geometry.setAttribute(name, a);
    }
    geometry.instanceCount = 0;
    const meshes = [material, plain].map((m) => {
      const mesh = new THREE.Mesh(geometry, m);
      mesh.frustumCulled = false;
      mesh.visible = false;
      mesh.name = 'lava';
      return mesh;
    });
    scene.add(meshes[0]);
    casters.add(meshes[1]);
    return { geometry, meshes, ...made };
  });
  const tiles = new Map();

  function show() {
    const n = groups.map(() => 0);
    for (const rows of tiles.values())
      for (let i = 0; i < rows.length; i += COLUMNS) {
        const k = Math.min(shapes - 1, Math.floor(((rows[i + 12] * 7.31) % 1) * shapes)), g = groups[k];
        if (n[k] >= most) continue;
        const o = n[k]++;
        g.spot.array.set(rows.slice(i, i + 4), 4 * o);
        g.size.array.set([rows[i + 4], rows[i + 5], rows[i + 6], 0], 4 * o);
        g.lean.array.set(rows.slice(i + 7, i + 9), 2 * o);
        g.hue.array.set([255 * rows[i + 9], 255 * rows[i + 10], 255 * rows[i + 11], 255 * rows[i + 12]], 4 * o);
      }
    groups.forEach((g, k) => {
      g.geometry.instanceCount = n[k];
      for (const m of g.meshes) m.visible = n[k] > 0;
      for (const a of [g.spot, g.size, g.lean, g.hue]) {
        a.clearUpdateRanges();
        a.addUpdateRange(0, a.itemSize * n[k]);
        a.needsUpdate = true;
      }
    });
  }

  let missing = [], ready = 0;
  return {
    /** Strew the tiles that have come near, a few in each frame. Returns true when something new throws a shadow. */
    update(x, z, all = false) {
      const wide = reach + TILE;
      let changed = false;
      if (all || !missing.length) {
        missing = [];
        for (let a = Math.floor((x - reach) / TILE); a <= (x + reach) / TILE; a++)
          for (let b = Math.floor((z - reach) / TILE); b <= (z + reach) / TILE; b++) {
            const d = Math.hypot((a + 0.5) * TILE - x, (b + 0.5) * TILE - z);
            if (d < wide && !tiles.has(`${a},${b}`) && kindAt((a + 0.5) * TILE, (b + 0.5) * TILE) >= 0) missing.push([d, a, b]);
          }
        missing.sort((p, q) => q[0] - p[0]);
      }
      for (let k = all ? Infinity : 2; k > 0 && missing.length; k--) {
        const [, a, b] = missing.pop();
        tiles.set(`${a},${b}`, strew(a, b, kindAt, heightAt, (u, v) => verge(u, v).edge));
        ready++;
      }
      // What came in is shown together, not tile by tile.
      if (ready && (all || !missing.length || ready > 11)) {
        for (const key of tiles.keys()) {
          const [a, b] = key.split(',').map(Number);
          if (Math.hypot((a + 0.5) * TILE - x, (b + 0.5) * TILE - z) > wide + 2 * TILE) tiles.delete(key);
        }
        ready = 0;
        show();
        changed = true;
      }
      return changed;
    },
    dispose() {
      for (const g of groups) {
        for (const m of g.meshes) m.removeFromParent();
        g.geometry.dispose();
      }
      material.dispose();
      plain.dispose();
      tiles.clear();
    },
  };
}
