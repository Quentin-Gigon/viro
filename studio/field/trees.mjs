/**
 * Swiss NFI LiDAR crown samples. Surveyed stem refinements in the City of Zürich.
 * See TREES.md for the source attribution, methods and limits.
 */
import * as THREE from '../vendor/three.module.js';

const limits = { alpine: 2304, buchenegg: 2304, zurich: 3072 };
const CELL = 192;
const HALF_DIAGONAL = CELL * Math.SQRT1_2;
const SHADOW_CELLS = 210 + HALF_DIAGONAL;

// Each tree is one ground position, measured height, crown width, texture index,
// repeatable variation and local canopy closure. The silhouette is shared by
// both levels of detail. The close mesh adds parallax, bark and side branches.
const vertex = `
#include <fog_pars_vertex>
attribute vec4 anchor;
attribute vec4 form;
uniform float range;
uniform float detailRange;
varying vec3 tint;
varying vec2 atlas;
varying float cutoff;
#ifdef DETAIL
  attribute vec3 stem; // local radius, branch layer, leaf cluster width
#else
  varying vec3 root;
#endif

void main() {
  vec3 p = anchor.xyz;
  float h = anchor.w, w = form.x, kind = form.y, seed = form.z;
  bool broad = kind > 3.5;
  vec2 toEye = cameraPosition.xz - p.xz;
  float distanceTo = length(toEye);
  vec2 across = vec2(toEye.y, -toEye.x) / max(distanceTo, .01);
  // The landscape also renders a directional orthographic shadow atlas.
  // A common orientation in that pass keeps silhouettes stable on the road.
  if (isOrthographic) {
    across = normalize(vec2(viewMatrix[0][0], viewMatrix[2][0]));
    toEye = vec2(-across.y, across.x) * 28.;
    distanceTo = 28.;
  }
  vec2 sun = vec2(-.7071, .7071);
  float warm = fract(seed * 13.71);
  float value = .84 + .16 * seed;
  tint = vec3(.94 + .13 * warm, .98, 1.13 - .15 * warm) * value;
  float u = seed > .5 ? uv.x : 1. - uv.x;
  float live = form.w * clamp(1. - w / h, .0, .8);
  float lift = live * (broad ? .28 : .14);
  float y = position.y;

  #ifdef DETAIL
    float f = 1. - smoothstep(.62 * detailRange, detailRange, distanceTo);
    if (f < .001) { gl_Position = vec4(2., 2., 2., 1.); return; }
    float angle = 6.2831853 * seed;
    vec2 r = vec2(cos(angle), sin(angle));
    mat2 rot = mat2(r, vec2(-r.y, r.x));
    vec2 branch = rot * position.xz;
    if (!broad && stem.y > .0) {
      y = .025 + 1.15 * (y - .22);
      branch *= 1.22 - .70 * stem.y;
    }
    float bend = sin(min(.5,y) * 12. + seed * 7.);
    p.xz += w * (branch + r * (.058 * y * bend * f));
    if (stem.z > .0) {
      float size = stem.z * f * (.84 + .18 * fract(7.7 * seed + stem.y));
      float cardHeight = (broad ? .51 : .35) * size;
      p.xz += across * (uv.x - .5) * w * size;
      y += (uv.y - (broad ? .1 : .31)) * cardHeight;
      float layer = floor(fract(stem.y * 3.14 + seed) * 2.);
      atlas = vec2((u + layer + (broad ? .0 : 2.)) * .25,
                   mix(broad ? .36 : .06, 1., uv.y) * .21875);
      tint *= (.78 + .22 * stem.y + .31 * dot(branch, sun));
      cutoff = .36 + .70 * (1. - f);
    } else {
      vec2 n = rot * normal.xz;
      float thickness = clamp(.036 * w + .002 * h, .12, .82);
      p.xz -= (toEye / max(distanceTo, .01)) * thickness *
               smoothstep(broad ? .22 : .10, broad ? .37 : .23, y);
      p.xz += n * stem.x * thickness * f;
      float lighting = .56 + .47 * max(.0, dot(n, sun));
      float under = 1. - form.w * .29;
      tint = mix(vec3(.33,.295,.238), vec3(.45,.404,.344), seed) * lighting * under;
      atlas = vec2(uv.x, y * h + seed * 4.);
      cutoff = -1.;
    }
    if (stem.y < .001 && y < .0) p.y -= .16;
  #else
    if (distanceTo > range) { gl_Position = vec4(2., 2., 2., 1.); return; }
    float falloff = 1. - smoothstep(.77 * range, range, distanceTo);
    float size = .82 + .18 * falloff;
    // Hide the flat stem inside the tapered mesh when detail is close.
    float cover = 1. - smoothstep(.55 * detailRange, .75 * detailRange, distanceTo);
    root = vec3(position.x, y, cover * (broad ? .257 : .124));
    p.xz += across * position.x * w * size;
    p.y -= (.22 + .016 * h) * (1. - smoothstep(.0, .21, y));
    atlas = vec2((mod(kind, 4.) + u) * .25, broad
      ? .21875 + uv.y * .3125 : .53125 + uv.y * .46875);
    // An exposed crown catches more of the south-west light. The understory
    // receives less skylight in a closed stand.
    tint *= (.89 + .135 * y + .13 * dot(sun, across) * position.x);
    tint *= 1. - form.w * .24 * (1. - y);
    cutoff = mix(.40, .22, smoothstep(40., 600., distanceTo)) + 1.02 * (1. - falloff);
    y *= size;
  #endif

  p.y += h * (y + lift * (1. - y) * smoothstep(.0, .21, y));
  vec4 mvPosition = viewMatrix * vec4(p, 1.);
  gl_Position = projectionMatrix * mvPosition;
  #include <fog_vertex>
}
`;

const fragment = `
#include <fog_pars_fragment>
uniform sampler2D leaves;
varying vec3 tint;
varying vec2 atlas;
varying float cutoff;
#ifndef DETAIL
  varying vec3 root;
#endif
void main() {
  vec3 c = tint;
  #ifdef DETAIL
    if (cutoff < .0) {
      float ridges = atlas.x * 138.23 + 1.73 * sin(50.26 * atlas.x + 1.8 * atlas.y);
      float knots = 2.1 * sin(31.416 * atlas.x + 3.2 * atlas.y) + .85 * cos(14.5 * atlas.y);
      float grain = sin(ridges + knots);
      c *= .96 + .16 * grain + .061 * cos(ridges * 2. + knots + 3.7 * atlas.y);
    } else
  #endif
  {
    vec4 pixel = texture2D(leaves, atlas);
    if (pixel.a < cutoff) discard;
    #ifndef DETAIL
      if (abs(root.x) < .038 * smoothstep(.0, .08, root.z - root.y)) discard;
    #endif
    // Premultiplication before mip filtering avoids dark fringes. This atlas
    // has baked lighting and uses the standard sRGB display space, as does fog.
    vec3 paint = pixel.rgb / max(.01, pixel.a);
    c *= mix(paint,vec3(dot(paint, vec3(.27,.61,.12))),.13);
  }
  gl_FragColor = vec4(c, 1.);
  #include <fog_fragment>
}
`;

function foliage(texture, range, detailRange, close) {
  return new THREE.ShaderMaterial({
    name: close ? 'Trunks and boughs' : 'Canopies',
    defines: close ? { DETAIL: 1 } : {},
    uniforms: {
      ...THREE.UniformsUtils.clone(THREE.UniformsLib.fog),
      leaves: { value: texture }, range: { value: range }, detailRange: { value: detailRange },
    },
    fog: true, vertexShader: vertex, fragmentShader: fragment,
    side: THREE.DoubleSide,
  });
}

function card() {
  const g = new THREE.InstancedBufferGeometry();
  // An intermediate row elongates the stem in a closed forest without
  // changing the height of the sampled crown.
  g.setAttribute('position', new THREE.Float32BufferAttribute([
    -.5,0,0, .5,0,0, -.5,.21,0, .5,.21,0, -.5,1,0, .5,1,0,
  ], 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute([0,0, 1,0, 0,.21, 1,.21, 0,1, 1,1], 2));
  g.setIndex([0,1,2, 1,3,2, 2,3,4, 3,5,4]);
  return g;
}

// One instanced, tapered 3D skeleton. A narrow root flare sinks into the
// measured terrain. Short limbs carry separate leaf clusters at different
// depths so nearby crowns change naturally as the rider passes.
function skeleton(low) {
  const xyz = [], normals = [], uv = [], stem = [], faces = [];
  function tube(path, layer, sides) {
    for (let i = 0; i < path.length; i++) {
      const [x,y,z,rad] = path[i];
      for (let j = 0; j <= sides; j++) {
        const k = xyz.length / 3, angle = j * Math.PI * 2 / sides;
        xyz.push(x,y,z);
        normals.push(Math.cos(angle),0,Math.sin(angle));
        uv.push(j / sides, y);
        stem.push(rad, layer, 0);
        if (i && j) faces.push(k-sides-2,k-1,k, k-sides-2,k,k-sides-1);
      }
    }
  }
  tube([[0,-.01,0,.82], [0,.026,0,.57], [0,.17,0,.47], [0,.38,0,.34], [0,.56,0,.14]], 0, low ? 5 : 8);
  const count = low ? 5 : 10;
  for (let i = 0; i < count; i++) {
    const t = (i + 1) / count;
    const a = 2.4 * i, len = .19 + .071 * Math.sin(i * 7.1);
    const x = Math.cos(a) * len, z = Math.sin(a) * len;
    const y = .211 + .417 * t, end = y + .073 + .03 * Math.sin(a);
    tube([[0,y,0,.175], [x*.58,end-.027,z*.58,.097], [x,end,z,.042]], t, 4);
    const k = xyz.length / 3;
    for (let j = 0; j < 4; j++) {
      xyz.push(x, end, z);
      normals.push(0,1,0);
      uv.push(j % 2, j >> 1);
      stem.push(0,t,.39 + .082 * Math.cos(i*1.32));
    }
    faces.push(k,k+1,k+2, k+1,k+3,k+2);
  }
  const g = new THREE.InstancedBufferGeometry();
  for (const [name, data, size] of [['position',xyz,3], ['normal',normals,3], ['uv',uv,2], ['stem',stem,3]]) {
    g.setAttribute(name, new THREE.Float32BufferAttribute(data, size));
  }
  g.setIndex(faces);
  return g;
}

function instances(geometry, array) {
  const data = new THREE.InstancedInterleavedBuffer(array, 8);
  geometry.setAttribute('anchor', new THREE.InterleavedBufferAttribute(data, 4, 0));
  geometry.setAttribute('form', new THREE.InterleavedBufferAttribute(data, 4, 4));
  geometry.instanceCount = array.length / 8;
  return data;
}

function decode(bytes) {
  if (bytes.byteLength < 16) throw new Error('Truncated tree samples');
  const data = new DataView(bytes);
  const count = data.getUint32(12,true);
  if (data.getUint32(0) !== 0x53435431 || !count || count > 250000 || bytes.byteLength !== 16 + 8 * count)
    throw new Error('Invalid tree samples');
  const east = data.getUint32(4,true), north = data.getUint32(8,true);
  const tiles = [];
  let previous = -1;
  for (let i = 16; i < bytes.byteLength; i += 8) {
    const e = east + data.getUint16(i,true) * .25;
    const n = north + data.getUint16(i+2,true) * .25;
    const height = data.getUint16(i+4,true);
    if (height < 450 || height > 5500 || data.getUint8(i+6) < 15) throw new Error('Invalid crown size');
    const x = Math.floor(e / CELL), y = Math.floor(n / CELL), key = x * 65536 + y;
    if (key !== previous) {
      tiles.push({ e: (x + .5) * CELL, n: (y + .5) * CELL, start: i, end: i });
      previous = key;
    }
    tiles[tiles.length - 1].end += 8;
  }
  return { data, east, north, tiles, count };
}

function groundTrees(source, tile, { east, north, heightAt }) {
  const { data } = source;
  const array = new Float32Array(tile.end - tile.start);
  let at = 0;
  for (let i = tile.start; i < tile.end; i += 8) {
    const e = source.east + data.getUint16(i,true) * .25;
    const n = source.north + data.getUint16(i+2,true) * .25;
    const y = heightAt(e,n);
    if (!Number.isFinite(y)) continue;
    const flags = data.getUint8(i+7);
    let hash = Math.imul(e * 4, 0x4c957f2d) ^ Math.imul(n * 4, 0x5851f42d);
    hash = Math.imul(hash ^ (hash >>> 16), 0x7feb352d);
    hash = (hash ^ (hash >>> 15)) >>> 0;
    array[at++] = e - east;
    array[at++] = y;
    array[at++] = north - n;
    array[at++] = data.getUint16(i+4,true) * .01;
    array[at++] = data.getUint8(i+6) * .1;
    array[at++] = (hash & 3) + ((flags & 128) ? 4 : 0);
    array[at++] = hash / 4294967296;
    array[at++] = (flags & 63) / 63;
  }
  return array.subarray(0,at);
}

function batch(group, geometry, material, count) {
  const data = instances(geometry, new Float32Array(count * 8));
  data.setUsage(THREE.DynamicDrawUsage);
  const mesh = new THREE.Mesh(geometry, material);
  // Only the nearest cells can project into the local directional shadow map.
  let shadowCount = 0, fullCount = 0;
  mesh.onBeforeRender = (_, __, camera) => {
    geometry.instanceCount = camera.isOrthographicCamera ? shadowCount : fullCount;
  };
  mesh.name = material.name;
  mesh.frustumCulled = false; // batch bounds are evaluated per cell below
  mesh.matrixAutoUpdate = false;
  mesh.visible = false;
  group.add(mesh);
  return {
    values: data.array,
    send(size, shadowSize = size) {
      shadowCount = shadowSize / 8;
      fullCount = geometry.instanceCount = size / 8;
      mesh.visible = size > 0;
      if (!size) return;
      data.clearUpdateRanges();
      data.addUpdateRange(0, size);
      data.needsUpdate = true;
    },
  };
}

export async function loadTrees(id) {
  if (!Object.hasOwn(limits, id)) throw new Error('No mapped trees for this course');
  const [source, image] = await Promise.all([
    fetch(new URL(`./${id}/trees.bin`, import.meta.url)).then(async response => {
      if (!response.ok) throw new Error(`Tree samples unavailable (${response.status})`);
      return decode(await response.arrayBuffer());
    }),
    new THREE.ImageLoader().loadAsync(new URL('./trees.webp', import.meta.url).href),
  ]);

  return function createTrees(options) {
    const { scene, east, north, low } = options;
    const texture = new THREE.Texture(image);
    texture.premultiplyAlpha = true;
    texture.anisotropy = low ? 1 : 2;
    texture.needsUpdate = true;
    const group = new THREE.Group();
    group.name = 'NFI vegetation';
    const range = low ? 1250 : limits[id];
    const detailRange = low ? 44 : 68;
    const silhouettes = foliage(texture, range, detailRange, false);
    const detail = foliage(texture, range, detailRange, true);
    // The 3.5 m minimum separation bounds the maximum number of nearby stems.
    const close = batch(group, skeleton(low), detail, low ? 1000 : 2050);
    const distant = batch(group, card(), silhouettes, source.count);
    const tiles = [];
    for (const tile of source.tiles) {
      const array = groundTrees(source, tile, options);
      if (array.length) tiles.push({ e: tile.e, n: tile.n, array, distance: 0 });
    }
    scene.add(group);

    const lastRotation = new THREE.Quaternion();
    let lastE = Infinity, lastN = Infinity, farE = Infinity, farN = Infinity;
    let lens = 0, disposed = false;
    const forward = new THREE.Vector3();
    const inSight = [];
    function update(e, n, camera) {
      if (disposed) return;
      // A padded field of view survives small turns and changes of lane.
      // Keep an all-round zone for the offscreen shadow camera.
      const perspective = camera?.isPerspectiveCamera;
      const zoom = perspective ? camera.projectionMatrix.elements[0] : 0;
      const rebuild = (e-farE)**2 + (n-farN)**2 >= 20*20 || zoom !== lens ||
        (perspective && Math.abs(lastRotation.dot(camera.quaternion)) < .9988);
      const near = (e-lastE)**2 + (n-lastN)**2 >= 4*4;
      if (!near && !rebuild) return;
      let size = 0;
      const maxD = detailRange + 6, x = e-east, z = north-n;
      let limit = Math.PI;
      if (rebuild) {
        inSight.length = 0;
        lens = zoom;
        farE = e;
        farN = n;
        if (perspective) {
          lastRotation.copy(camera.quaternion);
          camera.getWorldDirection(forward);
          if (Math.abs(forward.y) < .45 && zoom > 0) {
            forward.y = 0;
            forward.normalize();
            limit = Math.atan(1 / zoom) + .25;
          }
        }
      }
      const cos = Math.cos(limit), sin = Math.sin(limit);
      for (const tile of tiles) {
        const dx = tile.e-e, dz = n-tile.n, d = Math.sqrt(dx*dx + dz*dz);
        if (rebuild && d < range + HALF_DIAGONAL + 25) {
          // A circle intersects the view wedge if its centre lies no further
          // than its radius beyond either edge. Include a motion margin.
          const along = dx*forward.x + dz*forward.z;
          const across = Math.abs(dx*forward.z - dz*forward.x);
          if (d < SHADOW_CELLS || limit >= Math.PI/2 ||
              across * cos - along * sin < HALF_DIAGONAL + 40) {
            tile.distance = d;
            inSight.push(tile);
          }
        }
        if (!near || d > maxD + HALF_DIAGONAL) continue;
        const a = tile.array;
        for (let i = 0; i < a.length; i += 8) {
          if ((a[i]-x)**2 + (a[i+2]-z)**2 > maxD*maxD || size >= close.values.length) continue;
          for (let j = 0; j < 8; j++) close.values[size++] = a[i+j];
        }
      }
      if (near) {
        close.send(size);
        lastE = e;
        lastN = n;
      }
      if (rebuild) {
        // Front-to-back order reduces the cost of the overlapping cutouts.
        inSight.sort((a,b) => a.distance-b.distance);
        let offset = 0, shadowSize = 0;
        for (const tile of inSight) {
          distant.values.set(tile.array,offset);
          offset += tile.array.length;
          if (tile.distance < SHADOW_CELLS) shadowSize = offset;
        }
        distant.send(offset, shadowSize);
      }
    }
    function dispose() {
      if (disposed) return;
      disposed = true;
      group.removeFromParent();
      for (const mesh of group.children) mesh.geometry.dispose();
      group.clear();
      tiles.length = inSight.length = 0;
      silhouettes.dispose();
      detail.dispose();
      texture.dispose();
    }
    return { update, dispose };
  };
}
