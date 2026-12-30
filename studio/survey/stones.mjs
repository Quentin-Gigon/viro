/**
 * Boulders where the aerial photo shows them, with their measured size and direction. Each is one of a few cut stones,
 * stretched and turned.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';

/** The boulders of a square from its file. */
export function readStones(bytes, count, side) {
  if (bytes.length !== 15 * count) throw Error('Invalid list of stones');
  const two = (k, i) => bytes[2 * k * count + i] | (bytes[(2 * k + 1) * count + i] << 8), one = (k, i) => bytes[(6 + k) * count + i];
  const spot = new Float32Array(4 * count), size = new Float32Array(4 * count), hue = new Uint8Array(4 * count), lean = new Float32Array(2 * count);
  for (let i = 0; i < count; i++) {
    spot.set([(two(0, i) / 65535) * side, two(2, i) * 0.02, (two(1, i) / 65535) * side, (one(3, i) / 255) * Math.PI], 4 * i);
    size.set([one(0, i) * 0.025, one(2, i) * 0.05, one(1, i) * 0.025, 0], 4 * i);
    hue.set([one(4, i), one(5, i), one(6, i), (i * 53) & 255], 4 * i);
    lean.set([(one(7, i) - 128) / 127, (one(8, i) - 128) / 127], 2 * i);
  }
  return { count, spot, size, hue, lean };
}

export const stoneVertex = `
in vec4 spot,size,hue;
in vec2 lean;
#ifdef RIM
uniform float rim;
#endif
out vec3 path,skin,face;
flat out vec3 paint;
void main(){
  float c=cos(spot.w),s=sin(spot.w);
  // Above the ground it is as high as measured. Below it goes on far enough to fill the slope.
  vec3 all=vec3(size.x,position.y>0.?size.y:max(size.y,.7*size.z),size.z);
#ifdef RIM
  // Blocks that are only strewn round the rider grow out of the ground.
  all*=max(.001,1.-smoothstep(rim*.72,rim,length(spot.xz-cameraPosition.xz)));
#endif
  vec3 q=position*all,n=normalize(normal/max(all,vec3(.02)));
  // It leans with the ground, though not all the way.
  vec2 tip=lean*.8;
  vec3 up=vec3(tip.x,sqrt(max(.05,1.-dot(tip,tip))),tip.y);
  vec3 along=vec3(c,0.,s);
  along=normalize(along-up*dot(along,up));
  vec3 over=cross(along,up);
  vec3 w=along*q.x+up*q.y+over*q.z;
  face=normalize(along*n.x+up*n.y+over*n.z);
  skin=q+hue.a*37.;
  paint=hue.rgb*hue.rgb;
  path=spot.xyz+w-cameraPosition;
  gl_Position=projectionMatrix*viewMatrix*vec4(spot.xyz+w,1.);
}`;

export const stoneFragment = (matter) => `${common}${matter.glsl}
in vec3 path,skin,face;
flat in vec3 paint;
out vec4 colour;
void main(){
  float d=length(path),near=1.-smoothstep(25.,90.,d);
  vec3 n=normalize(face);
  vec3 a=abs(n);a=a*a*a;a/=a.x+a.y+a.z;
  vec3 q=skin*1.9;
  vec3 g=grainOf(ROCK,q.zy)*a.x+grainOf(ROCK,q.xz)*a.y+grainOf(ROCK,q.xy)*a.z;
  vec3 rx=reliefOf(ROCK,q.zy),ry=reliefOf(ROCK,q.xz),rz=reliefOf(ROCK,q.xy);
  vec3 bend=vec3(0.,rx.y,rx.x)*a.x+vec3(ry.x,0.,-ry.y)*a.y+vec3(rz.x,rz.y,0.)*a.z;
  float grain=dot(grainOf(CONCRETE,q.xz*1.3+q.y),vec3(.333));
  vec3 c=paint*mix(vec3(1.),g*grain,.2+.7*near);
  float spots=textureLod(relief,vec3(skin.xz*.21+skin.y*.13,float(SCREE)),2.).b;
#ifdef DRY
  // Lava is full of small holes. Only pale lichen grows on it.
  c*=.62+.55*textureLod(relief,vec3(skin.zy*2.3+skin.x*1.7,float(ROCK)),1.).b;
  c=mix(c,vec3(.23,.23,.19),smoothstep(.60,.80,spots)*.4);
#else
  // Lichen and moss on top, grass stains at the foot.
  c=mix(c,vec3(.10,.115,.045),smoothstep(.62,.82,spots)*smoothstep(.2,.8,n.y)*.55);
#endif
  vec3 tilt=normalize(n+bend*.7*near);
  vec2 free=pastOwn(path,n*.6,sun);
  float sunny=mix(1.,free.x,free.y);
  colour=vec4(show(through(c*lit(tilt,sunny,.78+.22*n.y),path)),1.);
}`;

/**
 * A stone with flat faces: what is left of a block after a dozen cuts. The edges are a little worn, so a narrow rim
 * round each face leans towards its neighbour. Small stones go without it.
 */
export function cut(seed, cuts, worn_ = true) {
  let s = (seed * 2654435761) >>> 0;
  const rand = () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0), s / 4294967296);
  for (let k = 0; k < 5; k++) rand();
  const planes = [];
  for (let tries = 0; planes.length < cuts && tries < 400; tries++) {
    const up = 2 * rand() - 1, turn = 2 * Math.PI * rand(), r = Math.sqrt(1 - up * up);
    const n = new THREE.Vector3(r * Math.cos(turn), up, r * Math.sin(turn));
    if (planes.every((p) => p.n.dot(n) < 0.78)) planes.push({ n, h: 0.66 + 0.3 * rand() });
  }
  // Its corners: where three planes meet and no other plane cuts them off.
  const corners = [], m = new THREE.Matrix3(), n = planes.length;
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) for (let k = j + 1; k < n; k++) {
    const [a, b, c] = [planes[i], planes[j], planes[k]];
    m.set(a.n.x, a.n.y, a.n.z, b.n.x, b.n.y, b.n.z, c.n.x, c.n.y, c.n.z);
    if (Math.abs(m.determinant()) < 1e-3) continue;
    const p = new THREE.Vector3(a.h, b.h, c.h).applyMatrix3(m.invert());
    if (p.length() < 1.9 && planes.every((q) => q.n.dot(p) < q.h + 1e-5)) corners.push({ p, on: [i, j, k] });
  }
  const size = new THREE.Vector3();
  for (const { p } of corners) size.set(Math.max(size.x, Math.abs(p.x)), Math.max(size.y, p.y), Math.max(size.z, Math.abs(p.z)));
  const spots = [], normals = [], index = [];
  planes.forEach(({ n: up }, f) => {
    const mine = corners.filter((c) => c.on.includes(f));
    if (mine.length < 3) return;
    const middle = mine.reduce((v, c) => v.add(c.p), new THREE.Vector3()).divideScalar(mine.length);
    const x = new THREE.Vector3().subVectors(mine[0].p, middle).normalize(), y = new THREE.Vector3().crossVectors(up, x);
    const angle = (c) => Math.atan2(y.dot(c.p) - y.dot(middle), x.dot(c.p) - x.dot(middle));
    mine.sort((a, b) => angle(a) - angle(b));
    const first = spots.length / 3, count = mine.length;
    for (const { p, on } of mine) {
      const worn = on.reduce((v, k) => v.add(planes[k].n), new THREE.Vector3()).normalize();
      const q = p.clone().addScaledVector(p, -0.035);
      const inner = middle.clone().lerp(p, 0.84);
      for (const [v, w] of worn_ ? [[q, worn], [inner, up]] : [[q, up.clone().lerp(worn, 0.4).normalize()]]) {
        spots.push(v.x / size.x, v.y / size.y, v.z / size.z);
        normals.push(w.x, w.y, w.z);
      }
    }
    for (let i = 0; i < count; i++) {
      if (!worn_) {
        if (i > 1) index.push(first, first + i - 1, first + i);
        continue;
      }
      const a = first + 2 * i, b = first + 2 * ((i + 1) % count);
      index.push(a, b, a + 1, a + 1, b, b + 1);
      if (i > 1) index.push(first + 1, first + 2 * i - 1, first + 2 * i + 1);
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  g.setIndex(index);
  return g;
}

export function createStones({ scene, casters, uniforms, matter, low }) {
  const reach = low ? 90 : 230, most = low ? 260 : 1500, shapes = low ? 4 : 8;
  const material = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: { ...uniforms, ...matter.uniforms }, vertexShader: stoneVertex, fragmentShader: stoneFragment(matter) });
  const plain = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: stoneVertex, fragmentShader: 'precision highp float;out vec4 colour;void main(){colour=vec4(1.);}' });
  const squares = new Map();
  const groups = Array.from({ length: shapes }, (_, k) => {
    const g = new THREE.InstancedBufferGeometry().copy(cut(3 + k, 12 + (k % 4) * 3));
    const [spot, size] = [0, 1].map(() => new THREE.InstancedBufferAttribute(new Float32Array(4 * most), 4));
    const lean = new THREE.InstancedBufferAttribute(new Float32Array(2 * most), 2);
    const hue = new THREE.InstancedBufferAttribute(new Uint8Array(4 * most), 4, true);
    for (const [name, a] of Object.entries({ spot, size, hue, lean })) {
      a.setUsage(THREE.DynamicDrawUsage);
      g.setAttribute(name, a);
    }
    g.instanceCount = 0;
    const meshes = [material, plain].map((m) => {
      const mesh = new THREE.Mesh(g, m);
      mesh.frustumCulled = false;
      mesh.visible = false;
      mesh.name = 'stones';
      return mesh;
    });
    scene.add(meshes[0]);
    casters.add(meshes[1]);
    return { meshes, spot, size, hue, lean, geometry: g };
  });
  let lastX = Infinity, lastZ = Infinity, dirty = true;
  return {
    add(name, stones, place) {
      squares.set(name, { stones, ...place });
      dirty = true;
    },
    drop(name) {
      dirty = squares.delete(name) || dirty;
    },
    /** Pick the stones that show at this distance. Returns true when they have changed. */
    update(x, z) {
      if (!dirty && Math.hypot(x - lastX, z - lastZ) < 8) return false;
      dirty = false;
      lastX = x;
      lastZ = z;
      const found = [];
      for (const s of squares.values()) {
        if (x < s.left - reach || x > s.left + s.side + reach || z < s.top - reach || z > s.top + s.side + reach) continue;
        const { spot, size } = s.stones;
        for (let i = 0; i < s.stones.count; i++) {
          const d = Math.hypot(s.left + spot[4 * i] - x, s.top + spot[4 * i + 2] - z), seen = size[4 * i] / Math.max(6, d);
          if (d < reach && seen > (low ? 0.012 : 0.0045)) found.push([seen, s, i]);
        }
      }
      found.sort((a, b) => b[0] - a[0]);
      const n = groups.map(() => 0);
      for (const [, s, i] of found.slice(0, most)) {
        const k = (i * 7 + s.stones.hue[4 * i]) % shapes, g = groups[k], o = 4 * n[k]++;
        g.spot.array.set([s.left + s.stones.spot[4 * i], s.base + s.stones.spot[4 * i + 1], s.top + s.stones.spot[4 * i + 2], s.stones.spot[4 * i + 3]], o);
        g.size.array.set(s.stones.size.subarray(4 * i, 4 * i + 4), o);
        g.hue.array.set(s.stones.hue.subarray(4 * i, 4 * i + 4), o);
        g.lean.array.set(s.stones.lean.subarray(2 * i, 2 * i + 2), o / 2);
      }
      groups.forEach((g, k) => {
        g.geometry.instanceCount = n[k];
        for (const m of g.meshes) m.visible = n[k] > 0;
        for (const a of [g.spot, g.size, g.hue, g.lean]) {
          a.clearUpdateRanges();
          a.addUpdateRange(0, a.itemSize * n[k]);
          a.needsUpdate = true;
        }
      });
      return true;
    },
    dispose() {
      for (const g of groups) {
        for (const m of g.meshes) m.removeFromParent();
        g.geometry.dispose();
      }
      material.dispose();
      plain.dispose();
      squares.clear();
    },
  };
}
