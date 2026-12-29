/**
 * Surveyed LV95/LN02 building surfaces from swissBUILDINGS3D with SWISSIMAGE
 * roof tints, ©swisstopo. See BUILDINGS.md for provenance and limitations.
 */
import * as THREE from '../vendor/three.module.js';

const routes = {
  alpine:    { cell: 300, range: 1800, mobile: 1120 },
  buchenegg: { cell: 200, range: 1000, mobile: 660 },
  zurich:    { cell: 160, range: 680, mobile: 420 },
};

// The varyings describe one actual plane. Only the surface treatment is
// illustrative. fwidth and distance fades keep small details stable in motion.
const surface = `
varying vec4 vPlane; // bay, storey, left roof plane, finish and storey count
varying vec4 vSite;  // above ground, right roof plane, bay count, variation
uniform sampler2D weathering;

float grain(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * vec3(.1031,.1137,.0973));
  q += dot(q, q.yzx + 19.19);
  return fract((q.x + q.y) * q.z);
}
float inset(vec2 p, vec2 size, float blur) {
  vec2 q = abs(p) - size;
  return 1. - smoothstep(-blur, blur, max(q.x, q.y));
}

vec3 finish(vec3 paint, float aspect) {
  float style = floor(vPlane.w + .001), levels = floor(fract(vPlane.w + .001) * 32.);
  bool attic = fract((vPlane.w + .001) * 32.) > .4;
  float level = vSite.x, eave = min(vPlane.z, vSite.y);
  vec2 uv = vPlane.xy;
  vec2 fw = fwidth(uv);
  float blur = max(.001, .55 * max(fw.x, fw.y));
  float near = 1. - smoothstep(.012, .067, blur);
  float visible = 1. - smoothstep(.11, .48, blur);
  // Mipmapped aggregate and a much coarser limewash stain.
  float chalk = texture2D(weathering, uv * 1.24).r - .5;
  float wash = texture2D(weathering, uv * .048).r - .5;
  paint *= 1. + .19 * chalk + .11 * wash;
  if (!gl_FrontFacing) return style < .0 ? mix(paint,vec3(.18,.13,.092),.48) : paint * .46;
  if (style < -.5) {
    if (style < -3.5) return paint;
    // Slate/metal seams follow the fall line. Warm pitched roofs get
    // overlapping rows of small tiles. A flat deck has no pitched pattern.
    float k = 1.;
    if (style > -1.5) {
      vec2 tile = uv / vec2(.229,.321);
      tile.x += mod(floor(tile.y), 2.) * .5;
      vec2 f = fract(tile);
      k = .86 + .22 * grain(floor(tile)) + .09 * f.x;
      k *= .73 + .27 * smoothstep(0., .13, min(f.x, f.y));
    } else if (style > -2.5) {
      float seam = fract(uv.x / .525);
      k = .96 + .08 * grain(vec2(floor(uv.x / .525), vSite.w));
      k += .26 * smoothstep(.95, 1., seam) - .30 * (1. - smoothstep(0., .06, seam));
    } else {
      k = .97 + .06 * grain(floor(uv * 6.));
    }
    return paint * mix(1., k, near);
  }

  // An occluded plinth, limewash or weathered boards, and a strip of
  // shade where the measured roof meets the facade.
  float seed = vSite.w, h = uv.y * 3.;
  if (style > 5.5) {
    float rib = min(fract(uv.x * 3.), .5);
    float steel = .8 + .18 * grain(vec2(floor(uv.x * 3.), .5));
    return vec3(.362,.39,.398) * (steel - near * .36 * (1. - smoothstep(.02,.06,rib)))
         * (.63 + .37 * smoothstep(.0, .42, eave));
  }
  bool timber = style > 2.5 && style < 3.5;
  bool chapel = style > 4.5;
  bool modern = style > 3.5 && !chapel;
  if (timber) {
    float board = h / .178;
    float value = .80 + .28 * grain(vec2(floor(board), seed)) + .08 * fract(board);
    paint *= mix(1., value * (.71 + .29 * smoothstep(0.,.12,fract(board))), near);
    paint = mix(vec3(.56,.51,.42) * (1. + .18 * chalk), paint, smoothstep(2.8, 2.87, h));
  }
  bool masonry = !timber && !modern && !chapel && seed < .65;
  float course = h * (h < .36 ? 3.0 : 2.0);
  float block = uv.x * 3.6 + .5 * mod(floor(course), 2.);
  float groove = min(fract(course), fract(block));
  float seam = near * (1. - smoothstep(.0,.07,groove));
  vec3 plinth = mix(vec3(.26,.239,.206), paint, .23);
  plinth *= .91 + .22 * grain(floor(vec2(block, course))) - .26 * seam;
  if (masonry && h < 2.95) paint *= .89 - .15 * seam;
  paint = mix(plinth, paint, smoothstep(.39, .43, h));
  float strip = abs(fract(uv.y + .5) - .5);
  if (masonry) paint *= 1. - near * .13 * (1. - smoothstep(.01, .026, strip));
  float edge = min(uv.x, abs(vSite.z) - uv.x);
  float occlusion = (.42 + .58 * smoothstep(-.10, 1.10, level))
                  * (.48 + .52 * smoothstep(0., .8, eave))
                  * (.83 + .17 * smoothstep(0., .085, edge));
  if (style < .5 || visible <= .0) return paint * occlusion;

  vec2 bay = floor(uv);
  vec2 p = fract(uv) - .5;
  float light = grain(bay + vec2(seed, 7.81));
  if (bay.y < 0. || bay.y >= levels) {
    if (attic && bay.y == levels) {
      vec2 vent = vec2(uv.x - abs(vSite.z) * .5, p.y + .24);
      float slat = near * fract(vent.y * 24.);
      float panel = inset(vent, vec2(.125,.132), blur);
      paint = mix(paint, vec3(.056,.049,.044) + .08 * slat, visible * panel);
    }
    return paint * occlusion;
  }
  bool door = vSite.z > .0 && bay.y == 0. && bay.x == floor(vSite.z * (.24 + seed * .52));
  vec2 extent = modern ? vec2(.338,.257) :
                (chapel ? vec2(.101,.30) : vec2(.153 + seed * .049,.24 - seed * .018));
  if (door) { p.y += .102; extent = vec2(.193,.354); }

  vec3 wall = paint;
  if (style > 1.5 && style < 3.5 && !door) {
    vec2 panel = vec2(abs(p.x) - .315, p.y);
    vec3 shutters = seed < .35 ? vec3(.085,.153,.118) :
                    (seed < .72 ? vec3(.117,.176,.199) : vec3(.256,.091,.053));
    shutters *= .95 + near * (.24 * fract(uv.y * 34.) - .1);
    wall = mix(wall, shutters, inset(panel, vec2(.082,.253), blur));
  }
  // A narrow reveal, painted frame and a reflected sky gradient. The
  // muntins and the sill recede before the opening itself becomes subpixel.
  wall *= 1. - .38 * inset(p + vec2(-.018,.031), extent + .044, blur * 1.65);
  vec3 frame = timber || seed > .25 ? vec3(.77,.736,.68) : vec3(.16,.14,.12);
  wall = mix(wall, frame, inset(p, extent + .029, blur));
  wall = mix(wall, vec3(.07,.057,.05), inset(p, extent + .008, blur));
  float reflection = smoothstep(-.15,.20,p.y + .09 * wash + .13 * aspect) * (.48 + .45 * light);
  vec3 glass = mix(vec3(.027,.041,.052), vec3(.247,.342,.424), reflection);
  if (light < .28 && p.y > .96 * light - .11) {
    glass = vec3(.31,.31,.28) * (.85 + .22 * near * fract(p.y * 46.));
  }
  if (light > .92) glass *= vec3(1.72,1.18,.79);
  if (door && p.y < -.04) glass = vec3(.12,.078,.049) * (1. + .45 * chalk);
  float bar = abs(p.x);
  if (modern) bar = abs(abs(p.x) - .138);
  if (!modern && seed < .68) bar = min(bar, abs(p.y - .091));
  if (door && p.y < -.04) bar = 1.;
  glass = mix(glass, frame, near * (1. - smoothstep(.003,.010 + blur, bar)));
  glass *= .74 + .26 * smoothstep(.0, .049, min(p.x + extent.x, extent.y - p.y));
  wall = mix(wall, glass, inset(p, extent, blur));
  float sill = inset(p + vec2(0.,extent.y + .039), vec2(extent.x + .057,.015), blur);
  wall = mix(wall, vec3(.73,.714,.66), sill * near);
  return mix(paint, wall, visible * smoothstep(.0,.19,level)) * occlusion;
}
`;

function material() {
  const m = new THREE.MeshLambertMaterial({ side: THREE.DoubleSide, vertexColors: true });
  m.name = 'Surveyed buildings';
  const pixels = new Uint8Array(128 * 128 * 4);
  let state = 19;
  for (let i = 0; i < pixels.length; i += 4) {
    state = Math.imul(1664525, state) + 1013904223;
    pixels[i] = state >>> 24;
  }
  const grain = new THREE.DataTexture(pixels, 128, 128);
  grain.wrapS = grain.wrapT = THREE.RepeatWrapping;
  grain.magFilter = THREE.LinearFilter;
  grain.minFilter = THREE.LinearMipmapLinearFilter;
  grain.generateMipmaps = grain.needsUpdate = true;
  m.addEventListener('dispose', () => grain.dispose());
  m.extensions = { derivatives: true };
  // Keep Three's lights, colour space, and scene fog. No lighting baked into
  // the imagery is applied to the walls.
  m.onBeforeCompile = shader => {
    shader.uniforms.weathering = { value: grain };
    shader.vertexShader = `
      attribute vec4 plane;
      attribute vec4 site;
      varying vec4 vPlane;
      varying vec4 vSite;
    ` + shader.vertexShader.replace('#include <begin_vertex>', `
      #include <begin_vertex>
      vPlane = plane / 128.;
      vSite = site / 128.;
    `);
    shader.fragmentShader = surface + shader.fragmentShader.replace('#include <color_fragment>', `
      #include <color_fragment>
      diffuseColor.rgb = finish(diffuseColor.rgb, abs(dot(normalize(vNormal), normalize(vViewPosition))));
    `);
  };
  return m;
}

function decode(bytes, step) {
  const data = new DataView(bytes);
  const u16 = at => data.getUint16(at, true);
  const u32 = at => data.getUint32(at, true);
  if (data.getUint32(0) !== 0x53424c31 || !u32(4)) throw new Error('Invalid building data');
  const tiles = new Map();
  let at = 8;
  for (let i = 0; i < u32(4); i++) {
    const e = u32(at), n = u32(at + 4), ground = u16(at + 8) / 10;
    const kind = data.getUint8(at + 10), seed = data.getUint8(at + 11);
    const count = u16(at + 12), roofs = u16(at + 14), floors = u16(at + 16);
    const walls = u16(at + 18), groups = u16(at + 20);
    const rgb = new Uint8Array(bytes, at + 22, 3);
    const points = at + 25;
    at = points + 6 * count;
    const planes = [];
    let total = 0;
    for (let g = 0; g < groups; g++, at += 2) {
      planes.push(u16(at) * 3);
      total += u16(at);
    }
    if (!roofs || !count || total !== walls || planes.includes(0)) throw new Error('Invalid building shell');
    const length = 3 * (roofs + floors + walls);
    const faces = count <= 256 ? new Uint8Array(bytes, at, length) : new Uint16Array(length);
    for (let k = 0; k < length; k++) {
      if (count > 256) faces[k] = u16(at + k * 2);
      if (faces[k] >= count) throw new Error('Invalid building vertex');
    }
    at += faces.byteLength;
    const x = Math.floor(e / step), y = Math.floor(n / step), key = x * 65536 + y;
    if (!tiles.has(key)) tiles.set(key, { e: (x + .5) * step, n: (y + .5) * step, items: [] });
    tiles.get(key).items.push({ data, e, n, ground, kind, seed, count, roofs, floors, rgb, points, planes, faces });
  }
  if (at !== bytes.byteLength) throw new Error('Extra building data');
  return [...tiles.values()];
}

const plaster = [0xf1e9d6, 0xeee2c6, 0xdeddd3, 0xe2d0b3, 0xf7efdf, 0xdac4b0, 0xc9c7bb, 0xfff9eb];
const wood = [0x91664a, 0x77503d, 0x886246, 0x865337, 0x715447];
const underside = new THREE.Color(0x81756c);

function finishFor(id, b, height) {
  const { seed, kind } = b;
  if (kind === 1) return 5; // church or chapel
  if (kind === 2) return 6; // elevated span
  if (kind === 4) return 4; // high-rise
  if (kind !== 0 || height < 3.3) return 0;
  if (id === 'alpine') return seed % 5 < 2 ? 3 : 2;
  if (id === 'buchenegg' && height < 12 && seed % 7 === 0) return 3;
  return seed % 5 === 0 ? 4 : (seed % 3 ? 1 : 2);
}

// Each edge appearing exactly once bounds a surveyed roof, including holes.
// A narrow fascia gives these edges thickness without inventing overhangs.
function roofEdges(b) {
  const edges = new Map();
  const { data, points, faces, count } = b;
  for (let i = 0; i < b.roofs * 3; i++) {
    const a = faces[i], c = faces[i % 3 === 2 ? i - 2 : i + 1];
    // Compare packed east/north pairs. A vertical edge cannot carry a
    // downward fascia and would produce two zero-area triangles.
    if (data.getUint32(points + a * 6) === data.getUint32(points + c * 6)) continue;
    const key = Math.min(a, c) * count + Math.max(a, c);
    if (!edges.delete(key)) edges.set(key, a * count + c);
  }
  return edges.values();
}

// Scan the endpoints of a measured wall plane, finding the eaves at either
// end. The facade grid is shared across the entire triangulation of this face.
function facade(vertices, faces, start, end) {
  let a = vertices[faces[start]], b = a, c = a, d = a;
  for (let k = start; k < end; k++) {
    const p = vertices[faces[k]];
    if (p.x < a.x) a = p;
    if (p.x > b.x) b = p;
    if (p.z < c.z) c = p;
    if (p.z > d.z) d = p;
  }
  if (d.z - c.z > b.x - a.x) { a = c; b = d; }
  const dx = b.x - a.x, dz = b.z - a.z, width = Math.hypot(dx, dz);
  const along = p => ((p.x - a.x) * dx + (p.z - a.z) * dz) / (width * width || 1);
  let left = a.y, right = b.y, peak = a;
  for (let k = start; k < end; k++) {
    const p = vertices[faces[k]], t = along(p);
    if (t < .02) left = Math.max(left, p.y);
    if (t > .98) right = Math.max(right, p.y);
    if (p.y > peak.y) peak = p;
  }
  const bend = along(peak);
  // Interpolate both slopes separately so the shader's shadow follows a
  // gable even when its centre is not a vertex of the lower wall triangles.
  const gable = bend > .02 && bend < .98 && peak.y > Math.max(left, right) + .15;
  const rise = gable ? (peak.y - left) / bend : right - left;
  const fall = gable ? (peak.y - right) / (1 - bend) : left - right;
  const attic = gable && bend > .39 && bend < .61 && peak.y > Math.max(left, right) + 2.2;
  return { along, width, a, b, left, right, rise, fall, attic };
}

function geometry(id, items, { east, north, heightAt, low }) {
  const rims = items.map(b => low ? [] : [...roofEdges(b)]);
  const size = items.reduce((sum, b, i) => sum + b.faces.length + 6 * rims[i].length, 0);
  const result = new THREE.BufferGeometry();
  function attribute(name, Type, width, normalized = false) {
    const attr = new THREE.BufferAttribute(new Type(size * width), width, normalized);
    result.setAttribute(name, attr);
    return attr;
  }
  const position = attribute('position', Float32Array, 3);
  const normal = attribute('normal', Int8Array, 3, true);
  const color = attribute('color', Uint8Array, 3, true);
  const plane = attribute('plane', Int16Array, 4);
  const site = attribute('site', Int16Array, 4);
  const direction = new THREE.Vector3(), side = new THREE.Vector3();
  const fixed = value => Math.round(Math.max(-255, Math.min(255, value)) * 128);
  let cursor = 0;

  for (let i = 0; i < items.length; i++) {
    const b = items[i], { data, ground, seed, faces, rgb } = b;
    const x = b.e - east, z = north - b.n;
    const vertices = [], terrain = new Map();
    let high = ground;
    for (let k = 0; k < b.count; k++) {
      const at = b.points + 6 * k;
      const p = new THREE.Vector3(x + data.getInt16(at, true) / 100,
        ground + data.getInt16(at + 4, true) / 100, z - data.getInt16(at + 2, true) / 100);
      high = Math.max(high, p.y);
      vertices.push(p);
    }
    const finish = finishFor(id, b, high - ground);
    const palette = finish === 3 ? wood : plaster;
    const paint = new THREE.Color(finish === 5 ? 0xfff6db : palette[seed % palette.length]);
    // Moderate cast shadows and colour spill in the orthophoto before
    // relighting. Keep the local roof's warm/cool balance and value.
    const grey = (rgb[0] + rgb[1] + rgb[2]) / 3;
    const channel = c => Math.min(.88, (.70 * c + .12 * grey + 24) / 255);
    const roof = new THREE.Color().setRGB(channel(rgb[0]), channel(rgb[1]), channel(rgb[2]), THREE.SRGBColorSpace);
    const tiles = rgb[0] > rgb[2] * 1.16 && rgb[0] > rgb[1] * 1.08;
    const trim = roof.clone().multiplyScalar(.50);
    const storey = finish === 5 ? 4.6 : (id === 'zurich' ? 3.25 : 2.96);
    let entrance = finish > 0 && finish < 5;

    function surfaceAt(p) {
      const key = Math.round((p.x - x) * 100) * 65536 + Math.round((p.z - z) * 100);
      if (!terrain.has(key)) {
        const h = heightAt(east + p.x, north - p.z);
        terrain.set(key, Number.isFinite(h) ? h : ground);
      }
      return terrain.get(key);
    }

    function vertex(p, colour, u, v, style, base = 0, left = 0, right = 0, bays = 0) {
      position.setXYZ(cursor, p.x, p.y, p.z);
      normal.setXYZ(cursor, direction.x, direction.y, direction.z);
      color.setXYZ(cursor, colour.r, colour.g, colour.b);
      plane.setXYZW(cursor, fixed(u), fixed(v), fixed(left), fixed(style));
      site.setXYZW(cursor++, fixed(base), fixed(right), fixed(bays), seed >> 1);
    }
    let start = 0;
    function facesUntil(end, emit) {
      for (; start < end; start += 3) {
        const a = vertices[faces[start]], b = vertices[faces[start + 1]], c = vertices[faces[start + 2]];
        direction.subVectors(b, a).cross(side.subVectors(c, a)).normalize();
        emit(a);
        emit(b);
        emit(c);
      }
    }
    facesUntil(b.roofs * 3, p => {
      const slope = Math.hypot(direction.x, direction.z);
      if (slope < .12) vertex(p, roof, p.x - x, p.z - z, -3);
      else vertex(p, roof, ((p.x - x) * direction.z - (p.z - z) * direction.x) / slope,
        (p.y - ground) / slope, tiles ? -1 : -2);
    });
    facesUntil(start + b.floors * 3, p => vertex(p, underside, 0, 0, -4));

    for (const length of b.planes) {
      const end = start + length;
      const { along, width, a, b, left, right, rise, fall, attic } = facade(vertices, faces, start, end);
      const bays = Math.max(1, Math.round(width / (finish === 5 ? 4.8 : 2.95)));
      const ha = surfaceAt(a), hb = surfaceAt(b);
      let base = Math.max(ground - .5, ha, hb);
      let door = false;
      if (entrance && bays > 1 && Math.abs(ha - hb) < .32 && Math.min(left, right) > base + 2.65) {
        const t = (Math.floor(bays * (.24 + (seed >> 1) / 128 * .52)) + .5) / bays;
        const step = heightAt(east + a.x + t * (b.x - a.x), north - a.z - t * (b.z - a.z));
        if (Math.abs(step - base) < .28) {
          base = step - .035;
          entrance = false;
          door = true;
        }
      }
      const height = Math.min(left, right) - base;
      const levels = Math.min(31, Math.max(1, Math.round(height / storey)));
      const spacing = Math.max(2.42, Math.min(storey * 1.2, height / levels));
      const style = (width < 2.05 || height < 2.36) && finish !== 6 ? 0 : finish;
      const detail = style + levels / 32 + (attic ? 1 / 64 : 0);
      facesUntil(end, p => {
        const t = along(p);
        vertex(p, paint, t * bays, (p.y - base) / spacing, detail,
          p.y - surfaceAt(p), left + t * rise - p.y, right + (1 - t) * fall - p.y, door ? bays : -bays);
      });
    }
    for (const pair of rims[i]) {
      const p = vertices[Math.floor(pair / b.count)], q = vertices[pair % b.count];
      direction.set(p.z - q.z, 0, q.x - p.x).normalize();
      const d = p.clone().addScaledVector(direction, .012);
      const f = q.clone().addScaledVector(direction, .012);
      d.y -= .135; f.y -= .135;
      for (const v of [p, d, f, p, f, q]) vertex(v, trim, 0, 0, -4);
    }
  }
  result.computeBoundingSphere();
  result.computeBoundingBox(); // for clear(): most tiles are out of its way
  return result;
}

export async function loadBuildings(id) {
  if (!Object.hasOwn(routes, id)) throw new Error('No mapped buildings for this course');
  const reply = await fetch(new URL(`./${id}/buildings.bin`, import.meta.url));
  if (!reply.ok) throw new Error(`Buildings unavailable (${reply.status})`);
  const { cell, range, mobile } = routes[id];
  const tiles = decode(await reply.arrayBuffer(), cell);

  return function createBuildings(options) {
    const { scene, low } = options;
    const root = new THREE.Group(), paint = material();
    root.name = 'swissBUILDINGS3D';
    scene.add(root);
    const radius = (low ? mobile : range) + cell * .71;
    const active = new Map();
    let previousE = Infinity, previousN = Infinity, disposed = false;
    function remove(tile) {
      const mesh = active.get(tile);
      root.remove(mesh);
      mesh.geometry.dispose();
      active.delete(tile);
    }
    function update(e, n) {
      if (disposed || Math.hypot(e - previousE, n - previousN) < 8) return;
      previousE = e; previousN = n;
      for (const tile of tiles) {
        const distance = Math.hypot(tile.e - e, tile.n - n);
        if (distance <= radius && !active.has(tile)) {
          const mesh = new THREE.Mesh(geometry(id, tile.items, options), paint);
          mesh.matrixAutoUpdate = false;
          mesh.name = 'Buildings';
          active.set(tile, mesh);
          root.add(mesh);
        } else if (distance > radius + cell && active.has(tile)) {
          remove(tile);
        }
        const mesh = active.get(tile);
        if (mesh) mesh.visible = distance <= radius;
      }
    }
    // How much of the straight way between two points {x,y,z} is free of buildings: 1 when all of it is.
    const probe = new THREE.Raycaster(), room = .3;
    function clear(from, to) {
      const { origin, direction } = probe.ray;
      const length = direction.subVectors(to, from).length();
      direction.divideScalar(length || 1);
      origin.copy(from);
      probe.far = length + room;
      const [wall] = probe.intersectObjects(root.children, false);
      return wall ? Math.max(0, wall.distance - room) / length : 1;
    }
    function dispose() {
      if (disposed) return;
      disposed = true;
      for (const tile of active.keys()) remove(tile);
      root.removeFromParent();
      paint.dispose();
    }
    return { update, clear, dispose };
  };
}
