/**
 * Dry walls of lava stones, the crescents round the vines of Lanzarote, and plastered garden walls. Where they stand, how
 * thick they are and their colour come from the map and the aerial photo (tools/survey/canary_fields.py), single stones do
 * not.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';
import { reader } from './squares.mjs';
import { cut, stoneFragment, stoneVertex } from './stones.mjs';

const RUBBLE = 0, PIT = 1, WHITE = 2; // what they are made of. 3 is bare blocks of concrete
const CELL = 125;

function random(seed) {
  let s = (seed * 2654435761) >>> 0;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0), s / 4294967296);
}

/** The walls of a square from its file, as columns. Wall i has the points first[i] to first[i + 1]. */
export function readWalls(bytes, { walls, points }) {
  const read = reader(bytes);
  const [kind, tall, thick, r, g, b, count] = Array.from({ length: 7 }, () => read.bytes(walls));
  const [x, y, z] = [0, 1, 2].map(() => Float32Array.from(read.column(points, 3), (v) => v / 50));
  const first = new Uint32Array(walls + 1);
  for (let i = 0; i < walls; i++) first[i + 1] = first[i] + count[i];
  if (read.left() || first[walls] !== points) throw Error('Invalid list of walls');
  return { count: walls, kind, tall, thick, hue: [r, g, b], x, y, z, first };
}

/** Points every `step` metres along a wall: x, y, z, the way it runs (x, z) and the metres from its beginning. */
function walk({ x, y, z, first }, i, step) {
  const a = first[i], b = first[i + 1], d = [0];
  for (let k = a + 1; k < b; k++) d.push(d[d.length - 1] + Math.hypot(x[k] - x[k - 1], z[k] - z[k - 1]));
  const long = d[d.length - 1], n = Math.max(1, Math.round(long / step)), out = [];
  for (let k = 0, j = 1; k <= n; k++) {
    const m = (long * k) / n;
    while (j < d.length - 1 && d[j] < m) j++;
    const p = a + j, wide = d[j] - d[j - 1] || 1, t = Math.min(1, (m - d[j - 1]) / wide);
    out.push([x[p - 1] + (x[p] - x[p - 1]) * t, y[p - 1] + (y[p] - y[p - 1]) * t, z[p - 1] + (z[p] - z[p - 1]) * t, (x[p] - x[p - 1]) / wide, (z[p] - z[p - 1]) / wide, m]);
  }
  // Round the corners a little.
  for (let k = 1; k < n; k++) {
    const vx = out[k + 1][0] - out[k - 1][0], vz = out[k + 1][2] - out[k - 1][2], l = Math.hypot(vx, vz) || 1;
    out[k][3] = vx / l;
    out[k][4] = vz / l;
  }
  return { rows: out, long };
}

// Across a wall: share of its thickness from the middle, share of its height. -1: below the ground.
const HEAP = [[-0.62, -1], [-0.52, 0.4], [-0.3, 0.92], [0.3, 0.96], [0.52, 0.44], [0.62, -1]], RIDGE = [[-0.56, -1], [0, 0.98], [0.56, -1]];
const DEEP = 0.3; // metres that they go on below the ground

/** Some walls as one mesh. */
function built(data, list, fine) {
  const position = [], skin = [], way = [], hue = [], index = [];
  const put = (x, y, z, u, v, up, made, t, c) => {
    position.push(x, y, z);
    skin.push(u, v, up, made);
    way.push(t[3] * 127, t[4] * 127, 0, 0);
    hue.push(c[0], c[1], c[2], 255);
    return position.length / 3 - 1;
  };
  for (const i of list) {
    const loose = data.kind[i] <= PIT, tall = data.tall[i] / 50, thick = data.thick[i] / 100, colour = data.hue.map((h) => h[i]);
    const rand = random(i + 3), { rows, long } = walk(data, i, loose ? (fine ? 0.5 : 1.5) : 4), from = rand() * 40;
    if (loose) {
      const across = fine ? HEAP : RIDGE, n = across.length, begin = position.length / 3, soft = data.kind[i] === PIT ? 0.9 : 1.6;
      rows.forEach((t, k) => {
        const [x, y, z, tx, tz, m] = t, end = Math.min(1, 0.32 + soft * Math.min(m, long - m)), high = tall * end * (0.84 + 0.3 * rand()), wide = thick * (0.88 + 0.24 * rand()), lean = (rand() - 0.5) * 0.1;
        let v = 0, before = null;
        across.forEach(([a, h], p) => {
          const o = a * wide + (h > 0 ? lean + (rand() - 0.5) * 0.06 : 0), up = h < 0 ? -DEEP : h * high * (0.94 + 0.12 * rand());
          if (before) v += Math.hypot(o - before[0], up - before[1]);
          before = [o, up];
          put(x - tz * o, y + up, z + tx * o, from + m, v, up, 0, t, colour);
          if (k && p) {
            const d = begin + k * n + p, b = d - 1, c = d - n, q = c - 1;
            index.push(q, c, b, b, c, d);
          }
        });
      });
      continue;
    }
    // A plastered wall or one of blocks: two sides, the top and both ends, each with its own corners.
    const made = data.kind[i] === WHITE ? 1 : 2, half = thick / 2, high = rows.map(() => tall);
    const corner = (t, k, o, up, u, v) => put(t[0] - t[4] * o, t[1] + up, t[2] + t[3] * o, u, v, up, made, t, colour);
    for (let k = 1; k < rows.length; k++) {
      const s = rows[k - 1], t = rows[k], a = high[k - 1], b = high[k];
      for (const [o1, u1, o2, u2] of [[-half, -DEEP, -half, 1], [-half, 1, half, 1], [half, 1, half, -DEEP]]) {
        const y = (v, h) => (v < 0 ? v : h), side = o1 === o2;
        const p = corner(s, k, o1, y(u1, a), s[5], side ? y(u1, a) : 0), q = corner(t, k, o1, y(u1, b), t[5], side ? y(u1, b) : 0);
        const r = corner(s, k, o2, y(u2, a), s[5], side ? y(u2, a) : thick), w = corner(t, k, o2, y(u2, b), t[5], side ? y(u2, b) : thick);
        index.push(p, r, q, q, r, w);
      }
    }
    for (const [t, sign] of [[rows[0], 1], [rows[rows.length - 1], -1]]) {
      const [p, q, r, w] = [[-half, -DEEP], [half, -DEEP], [-half, tall], [half, tall]].map(([o, up]) => corner(t, 0, o * sign, up, o, up));
      index.push(p, q, r, r, q, w);
    }
  }
  if (!index.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute('skin', new THREE.Float32BufferAttribute(skin, 4));
  g.setAttribute('way', new THREE.BufferAttribute(new Int8Array(way), 4, true));
  g.setAttribute('hue', new THREE.BufferAttribute(new Uint8ClampedArray(hue), 4, true));
  g.setIndex(index);
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return g;
}

const vertex = `
in vec4 skin,way,hue;
out vec3 path,face,along,paint;
out vec4 at;
void main(){
  at=skin;
  face=normal;
  along=vec3(way.x,0.,way.y);
  vec3 c=hue.rgb;
  paint=mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

const fragment = (matter) => `${common}${matter.glsl}
in vec3 path,face,along,paint;
in vec4 at;
out vec4 colour;
void main(){
  float d=length(path),near=1.-smoothstep(30.,120.,d);
  vec3 n=normalize(face),t=normalize(along-n*dot(along,n)+vec3(1e-5,0.,0.)),b=cross(n,t);
  vec3 c=paint,r;
  float rough=.9;
  if(at.w<.5){
    // Loose stones with dark gaps between them, and pale lichen on the old ones.
    vec2 q=at.xy*1.55;
    vec3 g=grainOf(SCREE,q);
    r=reliefOf(SCREE,q);
    float hollow=r.z-textureLod(relief,vec3(q/TILE[SCREE],float(SCREE)),5.).b;
    c*=mix(vec3(.80),g*mix(.32,1.12,smoothstep(-.24,.10,hollow)),near);
    float spots=textureLod(relief,vec3(at.xy*.37+.3,float(ROCK)),2.).b;
    c=mix(c,vec3(.20,.20,.165),smoothstep(.60,.80,spots)*.35*near);
  }else if(at.w<1.5){
    r=reliefOf(CONCRETE,at.xy*2.1)*vec3(.3,.3,1.);
    float wash=textureLod(relief,vec3(at.xy/7.,float(ROCK)),4.).b;
    c*=.84*(.90+.16*wash)*mix(vec3(1.),grainOf(CONCRETE,at.xy*1.3),.15*near);
    c*=1.-.28*smoothstep(.42,.0,at.z)*(.4+wash);
    rough=.3;
  }else{
    // Bare blocks are grey. The photo mixes them with the ground beside them.
    c=mix(vec3(dot(c,vec3(.3,.6,.1)))*vec3(1.03,1.,.94),c,.35);
    r=reliefOf(CONCRETE,at.xy*1.7)*vec3(.5,.5,1.);
    vec2 q=at.xy/vec2(.5,.25);
    q.x+=.5*mod(floor(q.y),2.);
    vec2 e=(.5-abs(fract(q)-.5))*vec2(.5,.25);
    c*=mix(vec3(1.),grainOf(CONCRETE,at.xy),.5*near)*(1.-.30*near*(1.-smoothstep(.006,.016,min(e.x,e.y))));
    rough=.5;
  }
  vec3 tilt=normalize(n+(t*r.x+b*r.y)*rough*near);
  vec2 free=pastOwn(path,n,sun);
  float open=(.62+.30*n.y)*(.62+.38*smoothstep(-.05,.45,at.z));
  colour=vec4(show(through(c*lit(tilt,mix(1.,free.x,free.y),open),path)),1.);
}`;

export function createWalls({ scene, casters, uniforms, matter, low }) {
  const reach = low ? 260 : 460, close = low ? 45 : 120, throwing = 120, around = low ? 9 : 23, most = low ? 700 : 1800, shapes = low ? 2 : 4;
  const material = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { ...uniforms, ...matter.uniforms }, vertexShader: vertex, fragmentShader: fragment(matter) });
  const plain = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, colorWrite: false });
  const rough = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { ...uniforms, ...matter.uniforms }, vertexShader: stoneVertex, fragmentShader: stoneFragment(matter), defines: { DRY: 1 } });
  const squares = new Map(), work = [];
  // Single stones on the walls right beside the rider.
  const stones = Array.from({ length: shapes }, (_, k) => {
    const g = new THREE.InstancedBufferGeometry().copy(cut(41 + k, 9 + k, false));
    const made = { spot: new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4), size: new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4), lean: new THREE.InstancedBufferAttribute(new Float32Array(2 * most), 2), hue: new THREE.InstancedBufferAttribute(new Uint8ClampedArray(4 * most), 4, true) };
    for (const [name, a] of Object.entries(made)) {
      a.setUsage(THREE.DynamicDrawUsage);
      g.setAttribute(name, a);
    }
    g.instanceCount = 0;
    const mesh = new THREE.Mesh(g, rough);
    mesh.frustumCulled = false;
    mesh.visible = false;
    mesh.name = 'wall stones';
    scene.add(mesh);
    return { mesh, geometry: g, ...made };
  });
  let lastX = Infinity, lastZ = Infinity;

  function shut(cell) {
    for (const m of cell.meshes) m.removeFromParent();
    cell.meshes[0]?.geometry.dispose();
    cell.meshes = [];
    cell.state = 0;
  }

  function pile(x, z) {
    const n = stones.map(() => 0);
    for (const s of squares.values())
      for (const c of s.cells) {
        if (c.far > around + CELL) continue;
        for (const i of c.list) {
          const { data } = s, k0 = data.first[i], tall = data.tall[i] / 50, thick = data.thick[i] / 100;
          if (data.kind[i] > PIT || Math.hypot(s.left + data.x[k0] - x, s.top + data.z[k0] - z) > around + 26) continue;
          const rand = random(i + 77), { rows, long } = walk(data, i, 0.3);
          for (const [px, py, pz, tx, tz, m] of rows) {
            const wx = s.left + px, wz = s.top + pz, away = Math.hypot(wx - x, wz - z), fade = Math.min(1, (around - away) / (around * 0.3));
            const high = tall * Math.min(1, 0.32 + (data.kind[i] === PIT ? 0.9 : 1.6) * Math.min(m, long - m));
            // One on the top, two on each side.
            for (const [o, h] of [[0, 1], [-0.42, 0.68], [0.42, 0.72], [-0.52, 0.3], [0.52, 0.28]]) {
              const dice = [rand(), rand(), rand(), rand(), rand()];
              if (fade <= 0 || dice[4] < 0.12) continue;
              const k = Math.min(shapes - 1, Math.floor(dice[0] * shapes)), g = stones[k];
              if (n[k] >= most) continue;
              const at = n[k]++, wide = o * thick + (dice[1] - 0.5) * 0.14 * (o ? 0.5 : 2), size = (0.095 + 0.085 * dice[2] * dice[2] + 0.03 * dice[3]) * fade, turn = dice[1] * 6.283;
              g.spot.array.set([wx - tz * wide + tx * (dice[2] - 0.5) * 0.2, s.base + py + high * h - 0.05 + (dice[3] - 0.5) * 0.08, wz + tx * wide + tz * (dice[2] - 0.5) * 0.2, turn], 4 * at);
              g.size.array.set([size * (1 + 0.35 * dice[3]), size * (0.7 + 0.3 * dice[1]), size, 0], 4 * at);
              g.lean.array.set([(dice[3] - 0.5) * 1.1, (dice[0] * 7.3 % 1 - 0.5) * 1.1], 2 * at);
              const tone = 0.80 + 0.34 * dice[2];
              g.hue.array.set([data.hue[0][i] * tone, data.hue[1][i] * tone, data.hue[2][i] * tone, dice[1] * 255], 4 * at);
            }
          }
        }
      }
    stones.forEach((g, k) => {
      g.geometry.instanceCount = n[k];
      g.mesh.visible = n[k] > 0;
      for (const a of [g.spot, g.size, g.lean, g.hue]) {
        a.clearUpdateRanges();
        a.addUpdateRange(0, a.itemSize * n[k]);
        a.needsUpdate = true;
      }
    });
  }

  return {
    add(name, data, { left, top, base }) {
      const cells = new Map();
      for (let i = 0; i < data.count; i++) {
        const k = data.first[i] + ((data.first[i + 1] - data.first[i]) >> 1), a = Math.floor(data.x[k] / CELL), b = Math.floor(data.z[k] / CELL), key = a * 100 + b;
        if (!cells.has(key)) cells.set(key, { x: left + (a + 0.5) * CELL, z: top + (b + 0.5) * CELL, list: [], meshes: [], state: 0, far: Infinity });
        cells.get(key).list.push(i);
      }
      squares.set(name, { data, cells: [...cells.values()], left, top, base });
      lastX = Infinity;
    },
    drop(name) {
      for (const c of squares.get(name)?.cells || []) shut(c);
      squares.delete(name);
      lastX = Infinity;
    },
    /** Build the walls that have come near. Returns true when something new throws a shadow. */
    update(x, z, all = false) {
      let changed = false;
      work.length = 0;
      for (const s of squares.values())
        for (const c of s.cells) {
          c.far = Math.hypot(Math.max(0, Math.abs(c.x - x) - CELL / 2), Math.max(0, Math.abs(c.z - z) - CELL / 2));
          const wanted = c.far < close || (c.state === 2 && c.far < close + 40) ? 2 : c.far < reach ? 1 : 0;
          if (wanted && wanted !== c.state) work.push([c.far, s, c, wanted]);
          else if (c.state && c.far > reach + CELL) shut(c);
        }
      work.sort((a, b) => a[0] - b[0]);
      for (const [far, s, c, wanted] of work.slice(0, all ? work.length : 1)) {
        const g = built(s.data, c.list, wanted === 2);
        shut(c);
        c.state = wanted;
        if (!g) continue;
        c.meshes = [new THREE.Mesh(g, material), new THREE.Mesh(g, plain)];
        for (const m of c.meshes) {
          m.position.set(s.left, s.base, s.top);
          m.updateMatrix();
          m.updateMatrixWorld(true);
          m.matrixAutoUpdate = false;
        }
        c.meshes[0].name = 'walls';
        scene.add(c.meshes[0]);
        if (wanted === 2) casters.add(c.meshes[1]);
        changed ||= far < throwing;
      }
      for (const s of squares.values()) for (const c of s.cells) if (c.meshes.length) c.meshes[1].visible = c.far < throwing;
      if (squares.size && Math.hypot(x - lastX, z - lastZ) > 2.5) {
        lastX = x;
        lastZ = z;
        pile(x, z);
      }
      return changed;
    },
    dispose() {
      for (const name of [...squares.keys()]) this.drop(name);
      for (const g of stones) {
        g.mesh.removeFromParent();
        g.geometry.dispose();
      }
      material.dispose();
      plain.dispose();
      rough.dispose();
    },
  };
}
