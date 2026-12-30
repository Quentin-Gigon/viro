/**
 * A cyclist on a road bike. The one in figure.mjs is shown as soon as it has loaded. Until then, and where it cannot
 * be loaded, a simple one made in this file rides. Both move in the same way.
 *
 * createRiders() builds the shared geometry once per scene. Each spawn() is a
 * cheap instance: shared buffers, one small material for its kit colour and a
 * handful of draw calls. spawn({ghost: true}) is a pale, see-through rider.
 *
 * Rider space: metres, +Y up, forward is -Z, origin on the road under the
 * bottom bracket. All palette values are display sRGB.
 */
import * as THREE from './vendor/three.module.js';
import { createFigure, figureMaterial, loadFigure } from './figure.mjs';

const { PI, sin, cos, atan2, acos, hypot, min, max, exp } = Math;
const clamp = (x, lo, hi) => min(max(x, lo), hi);

// Road bike, size 56, and a 1.78 m rider.
const WHEEL = 0.336;
const BB = new THREE.Vector3(0, 0.27, 0);
const REAR = new THREE.Vector3(0, WHEEL, 0.41);
const FRONT = new THREE.Vector3(0, WHEEL, -0.585);
const CRANK = 0.1725;
const THIGH = 0.43;
const SHIN = 0.455;
const HIP = new THREE.Vector3(0.105, 1.02, 0.17);
// The ankle sits just above and behind the pedal spindle.
const ANKLE = new THREE.Vector3(0, 0.075, 0.035);

const palette = {
  frame: 0x1b1d22,
  metal: 0x9aa1a7,
  tyre: 0x17181a,
  rim: 0x2a2d33,
  shorts: 0x15171c,
  skin: 0xd9a57f,
  glove: 0x24262b,
  sock: 0xf1efe9,
  shoe: 0xf6f5f2,
  sole: 0x2b2d31,
  lens: 0x161c26,
  lips: 0xa9644e,
  vent: 0x201417,
  saddle: 0x15161a,
  bar: 0x202226,
};

// A ghost's colours, and its place in the drawing order: both landscapes draw their sky last, at 99 and 100.
const GHOST = 0xa9dcff;
const GHOST_MARK = 0x1f97e6; // like its dot on the map (--ghost in ride.css)
const AFTER_SKY = 101;

const up = new THREE.Vector3(0, 1, 0);
const tmp = new THREE.Vector3();
const tmp2 = new THREE.Vector3();

// Collect parts into one non-indexed, flat-shaded buffer with a per-vertex
// colour and a kit flag. Kit vertices take the instance's jersey colour.
class Parts {
  constructor() {
    this.position = [];
    this.color = [];
    this.kit = [];
  }
  add(geometry, matrix, hex, kit = 0) {
    const g = geometry.index ? geometry.toNonIndexed() : geometry;
    g.applyMatrix4(matrix);
    const c = new THREE.Color(hex);
    const p = g.attributes.position.array;
    for (let i = 0; i < p.length; i += 3) {
      this.position.push(p[i], p[i + 1], p[i + 2]);
      this.color.push(c.r, c.g, c.b);
      this.kit.push(kit);
    }
    if (g !== geometry) g.dispose();
    geometry.dispose();
  }
  build() {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.position, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.color, 3));
    g.setAttribute('kit', new THREE.Float32BufferAttribute(this.kit, 1));
    g.computeVertexNormals();
    g.computeBoundingSphere();
    return g;
  }
}

// A tapered tube from a to b. sx widens it sideways (torso, thighs).
function tube(parts, a, b, r0, r1, hex, sides, kit = 0, sx = 1) {
  const length = a.distanceTo(b);
  if (length < 1e-4) return;
  const g = new THREE.CylinderGeometry(r1, r0, length, sides, 1, false);
  g.translate(0, length / 2, 0);
  g.scale(sx, 1, 1);
  const q = new THREE.Quaternion().setFromUnitVectors(up, tmp.subVectors(b, a).normalize());
  parts.add(g, new THREE.Matrix4().compose(a, q, new THREE.Vector3(1, 1, 1)), hex, kit);
}

function blob(parts, at, sx, sy, sz, hex, detail, kit = 0, rotation = null) {
  const g = new THREE.IcosahedronGeometry(1, detail);
  const m = new THREE.Matrix4().compose(
    at,
    rotation || new THREE.Quaternion(),
    new THREE.Vector3(sx, sy, sz),
  );
  parts.add(g, m, hex, kit);
}

function block(parts, at, w, h, d, hex, kit = 0, rotation = null) {
  const g = new THREE.BoxGeometry(w, h, d);
  parts.add(g, new THREE.Matrix4().compose(at, rotation || new THREE.Quaternion(), new THREE.Vector3(1, 1, 1)), hex, kit);
}

const v = (x, y, z) => new THREE.Vector3(x, y, z);

// The helmet: half an ellipsoid in panels that run from the forehead to the back, flat underneath so the face stays
// free. Some of the panels are vents.
function helmet(parts, at, sx, sy, sz, tilt) {
  const panels = 9, rows = 6, from = -0.2, span = PI - 2 * from;
  const point = (row, panel) => {
    const t = (PI * row) / rows, a = from + (span * panel) / panels;
    return [sx * cos(a) * sin(t), sy * sin(a) * sin(t), -sz * cos(t)];
  };
  const shells = { kit: [], vent: [] };
  for (let row = 0; row < rows; row++) {
    for (let panel = 0; panel < panels; panel++) {
      const a = point(row, panel), b = point(row, panel + 1), c = point(row + 1, panel + 1), d = point(row + 1, panel);
      const side = Math.abs(panel - (panels - 1) / 2);
      const vent = (side === 1 && row > 0 && row < 4) || (side === 3 && row > 1 && row < 4);
      shells[vent ? 'vent' : 'kit'].push(...a, ...b, ...c, ...a, ...c, ...d);
    }
    const [a, b, c, d] = [point(row, 0), point(row + 1, 0), point(row + 1, panels), point(row, panels)];
    shells.kit.push(...a, ...b, ...c, ...a, ...c, ...d);
  }
  const place = new THREE.Matrix4().compose(at, new THREE.Quaternion().setFromAxisAngle(v(1, 0, 0), tilt), v(1, 1, 1));
  for (const [name, xyz] of Object.entries(shells)) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(xyz, 3));
    parts.add(g, place, name === 'kit' ? 0xffffff : palette.vent, name === 'kit' ? 1 : 0);
  }
}

// Two-bone solve in the bike's side plane (y,z). Returns the middle joint.
// bend > 0 puts the knee forward of the hip-ankle line, bend < 0 behind it.
function joint(a, c, l1, l2, bend, out) {
  const dy = c.y - a.y, dz = c.z - a.z;
  const d = clamp(hypot(dy, dz), 0.05, l1 + l2 - 1e-4);
  const along = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
  const h = Math.sqrt(max(0, l1 * l1 - along * along));
  const uy = dy / d, uz = dz / d;
  // Perpendicular in the y-z plane, pointing forward (-z) for bend > 0.
  const py = -uz * bend, pz = uy * bend;
  out.set(a.x + (c.x - a.x) * along / d, a.y + uy * along + py * h, a.z + uz * along + pz * h);
  return out;
}

function frameParts(parts, low) {
  const s = low ? 5 : 7;
  const head = v(0, 0.835, -0.392), headLow = v(0, 0.685, -0.436);
  const seat = v(0, 0.78, 0.152);
  const saddle = v(0, 0.965, 0.208);
  // Frame tubes are kit coloured on alternating sections for a two-tone look.
  tube(parts, BB, headLow, 0.026, 0.022, palette.frame, s);
  tube(parts, seat, v(0, 0.812, -0.382), 0.018, 0.019, palette.frame, s);
  tube(parts, BB, seat, 0.02, 0.017, palette.frame, s);
  tube(parts, headLow, head, 0.022, 0.021, 0xffffff, s, 1);
  for (const x of [-0.062, 0.062]) {
    tube(parts, v(x * 0.5, BB.y, BB.z), v(x, REAR.y, REAR.z), 0.012, 0.009, palette.frame, s);
    tube(parts, v(x * 0.3, seat.y - 0.02, seat.z + 0.01), v(x, REAR.y + 0.005, REAR.z), 0.01, 0.008, palette.frame, s);
    tube(parts, v(x * 0.45, headLow.y, headLow.z), v(x * 0.85, FRONT.y, FRONT.z), 0.014, 0.008, palette.frame, s);
  }
  // A kit-coloured band across the down tube.
  tube(parts, v(0, 0.45, -0.17), v(0, 0.58, -0.32), 0.0275, 0.0265, 0xffffff, s, 1);
  tube(parts, seat, v(0, saddle.y - 0.02, saddle.z - 0.005), 0.0135, 0.0135, palette.metal, s);
  // Saddle: a wedge from nose to tail.
  tube(parts, v(0, saddle.y, saddle.z - 0.135), v(0, saddle.y + 0.012, saddle.z + 0.11), 0.016, 0.062, palette.saddle, s, 0, 1);
  // Stem, spacers, bars, hoods and drops.
  const clamp0 = v(0, 0.862, -0.49);
  tube(parts, head, v(0, 0.858, -0.402), 0.018, 0.018, palette.bar, s);
  tube(parts, v(0, 0.852, -0.398), clamp0, 0.015, 0.014, palette.bar, s);
  tube(parts, v(-0.205, 0.862, -0.49), v(0.205, 0.862, -0.49), 0.012, 0.012, palette.bar, s);
  for (const x of [-0.2, 0.2]) {
    const hood = v(x, 0.875, -0.585), drop = v(x, 0.745, -0.555);
    tube(parts, v(x, 0.862, -0.49), v(x, 0.86, -0.56), 0.012, 0.013, palette.bar, s);
    tube(parts, v(x, 0.86, -0.56), hood, 0.016, 0.015, palette.bar, s);
    tube(parts, v(x, 0.86, -0.565), v(x, 0.79, -0.6), 0.012, 0.012, palette.bar, s);
    tube(parts, v(x, 0.79, -0.6), drop, 0.012, 0.012, palette.bar, s);
    tube(parts, drop, v(x, 0.74, -0.49), 0.012, 0.012, palette.bar, s);
  }
  // A bottle in front of the seat tube.
  if (!low) tube(parts, v(0, 0.4, -0.012), v(0, 0.6, 0.048), 0.032, 0.032, 0xffffff, 6, 0);
}

// The bike frame and the rider above the hips never move relative to each
// other, so they share one buffer and one draw call.
function staticGeometry(low) {
  const parts = new Parts();
  frameParts(parts, low);
  bodyParts(parts, low);
  return parts.build();
}

function bodyParts(parts, low) {
  const s = low ? 5 : 7, d = low ? 0 : 1;
  const pelvis = v(0, 1.01, 0.175);
  const neck = v(0, 1.355, -0.215);
  const shoulder = [v(-0.185, 1.33, -0.2), v(0.185, 1.33, -0.2)];
  // Shorts and jersey. The torso tube is wide and slightly flattened.
  blob(parts, pelvis, 0.145, 0.105, 0.15, palette.shorts, d);
  tube(parts, v(0, 1.02, 0.15), v(0, 1.1, 0.07), 0.12, 0.13, palette.shorts, s, 0, 1.15);
  tube(parts, v(0, 1.07, 0.11), neck, 0.12, 0.13, 0xffffff, s, 1, 1.42);
  // A darker side panel and a white chest band on the jersey.
  tube(parts, v(0, 1.235, -0.07), v(0, 1.275, -0.115), 0.142, 0.145, 0xf2f2f2, s, 0, 1.43);
  blob(parts, v(0, 1.3, -0.17), 0.185, 0.08, 0.1, 0xffffff, d, 1);
  // The head looks up the road. In the front view it is about 35 pixels tall, so the face needs bold features.
  tube(parts, neck, v(0, 1.43, -0.32), 0.047, 0.045, palette.skin, s);
  tube(parts, v(0, 1.35, -0.215), v(0, 1.388, -0.262), 0.066, 0.056, 0xffffff, 7, 1);
  blob(parts, v(0, 1.482, -0.342), 0.078, 0.09, 0.094, palette.skin, 1);
  tube(parts, v(0, 1.36, -0.402), v(0, 1.452, -0.38), 0.036, 0.066, palette.skin, 7);
  tube(parts, v(0, 1.462, -0.434), v(0, 1.421, -0.446), 0.006, 0.016, palette.skin, 4);
  block(parts, v(0, 1.394, -0.436), 0.036, 0.008, 0.009, palette.lips);
  block(parts, v(0, 1.471, -0.443), 0.05, 0.032, 0.011, palette.lens);
  for (const x of [-1, 1]) {
    const turn = new THREE.Quaternion().setFromAxisAngle(v(0, 1, 0), -0.55 * x);
    block(parts, v(0.045 * x, 1.471, -0.4325), 0.05, 0.032, 0.011, palette.lens, 0, turn);
    tube(parts, v(0.066 * x, 1.475, -0.42), v(0.08 * x, 1.468, -0.335), 0.005, 0.005, palette.lens, 4);
    blob(parts, v(0.079 * x, 1.452, -0.33), 0.012, 0.024, 0.017, palette.skin, 0);
    tube(parts, v(0.081 * x, 1.51, -0.355), v(0.036 * x, 1.368, -0.398), 0.0055, 0.0055, palette.lens, 3);
  }
  helmet(parts, v(0, 1.514, -0.322), 0.106, 0.098, 0.15, 0.17);
  // Arms reach the hoods with a soft elbow, pointing slightly outward.
  for (const [i, sh] of shoulder.entries()) {
    const x = i ? 1 : -1;
    const hand = v(0.2 * x, 0.885, -0.57);
    const elbow = v(0.215 * x, 1.1, -0.36);
    // Solve the elbow so both arm segments have their nominal length.
    const mid = joint(v(sh.x, sh.y, sh.z), hand, 0.29, 0.3, -1, v());
    elbow.y = mid.y; elbow.z = mid.z;
    blob(parts, sh, 0.06, 0.06, 0.06, 0xffffff, 0, 1);
    tube(parts, sh, elbow, 0.05, 0.043, 0xffffff, s, 1);
    tube(parts, elbow, v(elbow.x + (hand.x - elbow.x) * 0.1, elbow.y + (hand.y - elbow.y) * 0.1, elbow.z + (hand.z - elbow.z) * 0.1), 0.041, 0.04, 0xffffff, s, 1);
    tube(parts, elbow, hand, 0.037, 0.031, palette.skin, s);
    blob(parts, hand, 0.038, 0.032, 0.048, palette.glove, 0);
  }
}

function wheelGeometry(low) {
  const parts = new Parts();
  const rot = new THREE.Quaternion().setFromAxisAngle(v(0, 1, 0), PI / 2);
  const ring = (r, tubeR, hex, radial, seg) => {
    const g = new THREE.TorusGeometry(r, tubeR, radial, seg);
    parts.add(g, new THREE.Matrix4().compose(v(0, 0, 0), rot, v(1, 1, 1)), hex);
  };
  ring(WHEEL - 0.014, 0.0145, palette.tyre, low ? 4 : 5, low ? 18 : 28);
  // Deep rims read well at a distance, with a pale band that shows rotation.
  ring(WHEEL - 0.045, 0.019, palette.rim, 4, low ? 18 : 28);
  const spokes = low ? 6 : 16;
  for (let i = 0; i < spokes; i++) {
    const a = (2 * PI * i) / spokes;
    const end = v(0, cos(a) * (WHEEL - 0.06), sin(a) * (WHEEL - 0.06));
    tube(parts, v(i % 2 ? 0.02 : -0.02, 0, 0), end, low ? 0.006 : 0.0028, low ? 0.006 : 0.0028, palette.metal, 3);
  }
  // Two light rim decals so turning is legible even at speed.
  for (const a of [0, PI]) {
    const q = new THREE.Quaternion().setFromAxisAngle(v(1, 0, 0), a);
    block(parts, v(0, cos(a) * (WHEEL - 0.045), sin(a) * (WHEEL - 0.045)), 0.042, 0.016, 0.11, 0xe9e6de, 0, q);
  }
  tube(parts, v(-0.05, 0, 0), v(0.05, 0, 0), 0.02, 0.02, palette.metal, 6);
  return parts.build();
}

function crankGeometry(low) {
  const parts = new Parts();
  const ring = new THREE.CylinderGeometry(0.105, 0.105, 0.006, low ? 10 : 18);
  ring.rotateZ(PI / 2);
  parts.add(ring, new THREE.Matrix4().makeTranslation(0.05, 0, 0), palette.metal);
  tube(parts, v(-0.075, 0, 0), v(0.075, 0, 0), 0.02, 0.02, palette.metal, 6);
  for (const x of [-1, 1]) {
    // Crank arms point opposite ways along local +/-Y.
    const end = v(0.075 * x, CRANK * x, 0);
    tube(parts, v(0.075 * x, 0, 0), end, 0.014, 0.011, palette.bar, 5);
    block(parts, v(0.105 * x, CRANK * x, 0), 0.07, 0.014, 0.085, palette.bar);
  }
  return parts.build();
}

// Thigh: hip at the origin, knee at +Y * THIGH.
function thighGeometry(low) {
  const parts = new Parts();
  const s = low ? 5 : 7;
  tube(parts, v(0, 0, 0), v(0, THIGH * 0.72, 0), 0.075, 0.06, palette.shorts, s, 0, 0.95);
  tube(parts, v(0, THIGH * 0.72, 0), v(0, THIGH, 0), 0.052, 0.048, palette.skin, s);
  return parts.build();
}

// Shin: knee at the origin, ankle at +Y * SHIN. The foot hangs off the ankle
// toward local -Z, which the leg solver keeps pointing along the bike.
function shinGeometry(low) {
  const parts = new Parts();
  const s = low ? 5 : 7;
  tube(parts, v(0, 0, 0), v(0, SHIN * 0.78, 0), 0.05, 0.034, palette.skin, s);
  tube(parts, v(0, SHIN * 0.78, 0), v(0, SHIN, 0), 0.034, 0.033, palette.sock, s);
  return parts.build();
}

function footGeometry() {
  const parts = new Parts();
  // Ankle at the origin, toe forward (-Z), sole down.
  block(parts, v(0, -0.035, -0.06), 0.085, 0.07, 0.235, palette.shoe);
  block(parts, v(0, -0.073, -0.06), 0.09, 0.012, 0.24, palette.sole);
  return parts.build();
}

// Lambert lights in linear space; the scenery tints are display RGB.
const linear = (tint) => {
  const c = new THREE.Color().setRGB(...tint, THREE.SRGBColorSpace);
  return [c.r, c.g, c.b].map((x) => x.toFixed(4));
};

// Kit colour and an optional scene shadow lookup, injected into a Lambert
// material so the rider is lit by the scene's own sun and sky lights.
// A ghost takes its kit colour nearly everywhere, and glows a little to show up at night too.
function riderMaterial(shade, kit, ghost = false) {
  const m = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, transparent: ghost });
  if (ghost) m.emissive.set(kit).multiplyScalar(0.4);
  m.userData.kit = { value: new THREE.Color(kit) };
  m.onBeforeCompile = (shader) => {
    shader.uniforms.kitColor = m.userData.kit;
    if (shade) Object.assign(shader.uniforms, shade.uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float kit;\nvarying vec3 riderWorld;')
      .replace('#include <color_vertex>', '#include <color_vertex>\nvColor = mix(vColor, kitColor, ' + (ghost ? 'max(kit, .7)' : 'kit') + ');')
      .replace('#include <common>', '#include <common>\nuniform vec3 kitColor;')
      .replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\nriderWorld = (modelMatrix * vec4(transformed, 1.)).xyz;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 riderWorld;\n' + (shade ? shade.glsl : ''))
      .replace('#include <opaque_fragment>',
        (shade ? 'outgoingLight *= mix(vec3(1.), vec3(' + linear(shade.tint).join(',') + '), sceneShade(riderWorld));\n' : '') +
        '#include <opaque_fragment>');
  };
  m.customProgramCacheKey = () => 'viro-rider' + (shade ? '-shade' : '') + (ghost ? '-ghost' : '');
  return m;
}

// The rider's own shadow multiplies the road under it. Where a tree or a house already shades the road, only the part
// that is still missing is added, so that the overlap is no darker than either shadow alone.
function shadowMaterial(tint, ground) {
  const m = new THREE.MeshBasicMaterial({
    // Tints are display RGB, like the scenery shaders that draw the road.
    color: new THREE.Color().setRGB(...tint, THREE.SRGBColorSpace),
    blending: THREE.CustomBlending,
    blendEquation: THREE.AddEquation,
    blendSrc: THREE.ZeroFactor,
    blendDst: THREE.SrcColorFactor,
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    polygonOffsetUnits: -4,
    // Each pixel darkens once, even where the legs, wheels and frame overlap.
    stencilWrite: true,
    stencilRef: 1,
    stencilFunc: THREE.NotEqualStencilFunc,
    stencilZPass: THREE.ReplaceStencilOp,
    fog: false,
  });
  if (!ground) return m;
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, ground.uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 riderWorld;')
      // Flattening a part onto the road scales w too.
      .replace('#include <project_vertex>', '#include <project_vertex>\nvec4 onRoad = modelMatrix * vec4(transformed, 1.);\nriderWorld = onRoad.xyz / onRoad.w;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 riderWorld;\n' + ground.glsl)
      .replace('#include <colorspace_fragment>',
        '#include <colorspace_fragment>\ngl_FragColor.rgb = min(vec3(1.), gl_FragColor.rgb / mix(vec3(1.), vec3(' + ground.tint.map((x) => x.toFixed(4)).join(',') + '), groundShade(riderWorld)));');
  };
  m.customProgramCacheKey = () => 'viro-rider-shadow';
  return m;
}

/**
 * options.low    fewer facets, no spokes detail, a blob instead of a cast shadow
 * options.shade  {glsl, uniforms, tint}: glsl defines float sceneShade(vec3 world), 1 in full shade. It darkens the rider.
 * options.ground the same for the road: glsl defines float groundShade(vec3 world), and tint is what the road is
 *                multiplied by in full shade
 * options.shadow display-RGB multiplier for the rider's own shadow on the road
 * options.plain  true keeps the simple rider
 */
export function createRiders(scene, options = {}) {
  const low = !!options.low;
  const shadowTint = options.shadow || [0.56, 0.62, 0.71];
  const geometry = {
    static: staticGeometry(low),
    wheel: wheelGeometry(low),
    crank: crankGeometry(low),
    thigh: thighGeometry(low),
    shin: shinGeometry(low),
    foot: footGeometry(),
    mark: new THREE.ConeGeometry(0.4, 1, 4).rotateX(PI), // points down
  };
  let blobGeometry = null;
  if (low) {
    blobGeometry = new THREE.CircleGeometry(1, 16);
    blobGeometry.rotateX(-PI / 2);
  }
  const darken = shadowMaterial(shadowTint, options.ground);
  const riders = new Set();
  let figure = null, gone = false;
  if (globalThis.document && !options.plain) {
    loadFigure().then((loaded) => {
      if (gone) return;
      figure = loaded;
      for (const r of riders) r.dress();
    }, (error) => console.warn('The simple rider stays:', error.message));
  }

  function spawn({ ghost = false, color = ghost ? GHOST : 0xd52b1e } = {}) {
    let material = riderMaterial(options.shade, color, ghost);
    // A ghost draws its depth first. Then only its nearest surface shows, not every part behind it.
    let depth = ghost ? riderMaterial(options.shade, color, true) : null;
    if (ghost) depth.colorWrite = false;
    const root = new THREE.Group();
    root.name = 'Rider';
    const bike = new THREE.Group();
    root.add(bike);
    const add = (g, parent = bike) => {
      const mesh = new THREE.Mesh(g, material);
      mesh.frustumCulled = false;
      parent.add(mesh);
      if (ghost) {
        const first = new THREE.Mesh(g, depth);
        first.frustumCulled = false;
        first.renderOrder = AFTER_SKY;
        mesh.renderOrder = AFTER_SKY + 1;
        mesh.add(first);
      }
      return mesh;
    };
    add(geometry.static);
    const rear = add(geometry.wheel), front = add(geometry.wheel);
    rear.position.copy(REAR);
    front.position.copy(FRONT);
    const crank = add(geometry.crank);
    crank.position.copy(BB);
    const legs = [-1, 1].map((side) => ({
      side,
      thigh: add(geometry.thigh),
      shin: add(geometry.shin),
      foot: add(geometry.foot),
    }));
    let mark = null;
    if (ghost) {
      mark = new THREE.Mesh(geometry.mark, new THREE.MeshBasicMaterial({ color: GHOST_MARK, transparent: true }));
      mark.renderOrder = AFTER_SKY + 1;
      root.add(mark);
    }
    scene.add(root);

    // The rider's shadow lies on the road plane under the bike. High detail
    // projects every part along the sun; Light 3D uses one soft oval.
    const shadowRoot = new THREE.Group();
    shadowRoot.name = 'Rider shadow';
    shadowRoot.matrixAutoUpdate = false;
    let casters = [], detailed = null;
    if (ghost) {
      // It has no shadow.
    } else if (low) {
      const m = new THREE.Mesh(blobGeometry, darken);
      m.matrixAutoUpdate = false;
      m.frustumCulled = false;
      m.renderOrder = 5;
      shadowRoot.add(m);
    } else {
      bike.traverse((o) => {
        if (!o.isMesh) return;
        const m = new THREE.Mesh(o.geometry, darken);
        m.matrixAutoUpdate = false;
        m.frustumCulled = false;
        m.renderOrder = 5;
        shadowRoot.add(m);
        casters.push([o, m]);
      });
    }
    scene.add(shadowRoot);

    /** The simple rider makes way for the one in detail. */
    function dress() {
      if (detailed) return;
      const mesh = (g, m, skeleton) => {
        const made = skeleton ? new THREE.SkinnedMesh(g, m) : new THREE.Mesh(g, m);
        if (skeleton) made.bind(skeleton, new THREE.Matrix4());
        made.frustumCulled = false;
        return made;
      };
      const old = [material, depth];
      const kit = material.userData.kit.value.getHex();
      material = figureMaterial(figure, { shade: options.shade, kit, ghost });
      if (ghost) {
        depth = figureMaterial(figure, { shade: options.shade, kit, ghost });
        depth.colorWrite = false;
      }
      bike.clear();
      detailed = createFigure(figure, (g, skeleton) => {
        const made = mesh(g, material, skeleton);
        if (ghost) {
          const first = mesh(g, depth, skeleton);
          first.renderOrder = AFTER_SKY;
          made.renderOrder = AFTER_SKY + 1;
          made.add(first);
        }
        return made;
      });
      bike.add(detailed.root);
      for (const m of old) m?.dispose();
      if (!ghost && !low) {
        shadowRoot.clear();
        casters = Object.values(detailed.meshes).map((part) => {
          const m = mesh(part.geometry, darken, part.skeleton);
          // Bones already put their points where they are in the world.
          if (part.skeleton) m.bindMode = 'detached';
          m.matrixAutoUpdate = false;
          m.renderOrder = 5;
          shadowRoot.add(m);
          return [part, m];
        });
      }
    }

    let crankAngle = 0, wheelAngle = 0, lean = 0, rpm = 0, shown = true;
    const basis = new THREE.Matrix4();
    const right = new THREE.Vector3(), lift = new THREE.Vector3(), back = new THREE.Vector3();
    const flatten = new THREE.Matrix4();
    const hip = new THREE.Vector3(), ankle = new THREE.Vector3(), knee = new THREE.Vector3();
    const dir = new THREE.Vector3();
    const q = new THREE.Quaternion();
    const roll = new THREE.Quaternion();

    function poseLeg(leg, angle) {
      const x = leg.side * 0.105;
      // Pedal spindle on the crank circle; ankle just above and behind.
      const py = BB.y + CRANK * cos(angle), pz = BB.z - CRANK * sin(angle);
      ankle.set(x * 0.98, py + ANKLE.y, pz + ANKLE.z);
      hip.set(x, HIP.y, HIP.z);
      joint(hip, ankle, THIGH, SHIN, 1, knee);
      knee.x = x * 1.08;
      leg.thigh.position.copy(hip);
      leg.thigh.quaternion.setFromUnitVectors(up, dir.subVectors(knee, hip).normalize());
      leg.shin.position.copy(knee);
      leg.shin.quaternion.setFromUnitVectors(up, dir.subVectors(ankle, knee).normalize());
      // The foot follows the pedal with a little ankling through the stroke.
      leg.foot.position.copy(ankle);
      leg.foot.rotation.set(-0.12 + 0.22 * sin(angle + 0.6), 0, 0);
    }

    /**
     * pose.position  road contact under the bottom bracket (world)
     * pose.forward   unit travel direction, pitched with the road
     * pose.turn      signed curvature (1/m), positive to the right
     * pose.speed     m/s, pose.cadence rpm or null, pose.dt seconds
     * pose.sun       unit vector toward the sun
     * pose.camera    for a ghost: it fades away right in front of the camera
     */
    function update(pose) {
      const dt = clamp(pose.dt || 0, 0, 0.1);
      const speed = max(0, pose.speed || 0);
      // Pedal at the measured cadence. Without a cadence sensor, turn the legs
      // at a plausible cadence while moving; freewheel when power stops.
      const measured = Number.isFinite(pose.cadence) ? pose.cadence : null;
      const wanted = speed < 0.25 ? 0 : measured ?? (pose.coasting ? 0 : clamp(62 + speed * 3.2, 0, 96));
      rpm += (wanted - rpm) * (1 - exp(-dt * 6));
      if (rpm < 1 && wanted === 0) rpm = 0;
      crankAngle = (crankAngle + (rpm / 60) * 2 * PI * dt) % (2 * PI);
      wheelAngle = (wheelAngle + (speed / WHEEL) * dt) % (2 * PI);
      const wantLean = clamp(-atan2(speed * speed * (pose.turn || 0), 9.81), -0.5, 0.5);
      lean += (wantLean - lean) * (1 - exp(-dt * 4));
      if (!Number.isFinite(lean)) lean = 0;

      if (detailed) {
        detailed.pose({ crank: crankAngle, wheel: wheelAngle, turn: pose.turn, lean, rpm, dt });
        for (const m of [material, depth]) m?.userData.sun.value.copy(pose.sun);
      } else {
        rear.rotation.x = front.rotation.x = -wheelAngle;
        crank.rotation.x = -crankAngle;
        // The right crank (local +Y arm at angle 0) leads the left by half a turn.
        poseLeg(legs[1], crankAngle);
        poseLeg(legs[0], crankAngle + PI);
      }

      const f = pose.forward;
      right.crossVectors(f, up).normalize();
      lift.crossVectors(right, f).normalize();
      back.copy(f).negate();
      basis.makeBasis(right, lift, back);
      root.position.copy(pose.position);
      root.quaternion.setFromRotationMatrix(basis);
      // Lean about the contact line, so both tyres stay on the road.
      roll.setFromAxisAngle(v(0, 0, 1), lean);
      root.quaternion.multiply(roll);
      if (ghost) {
        // Clear right in front of the camera, see-through beside the rider and solid where it is only a few pixels
        // tall. From there on a mark above its head shows where it is, always at the same size on the screen.
        const away = pose.camera ? tmp.copy(pose.position).addScaledVector(up, 1).distanceTo(pose.camera) : 10;
        material.opacity = clamp((away - 1.1) / 1.7, 0, 1) * (0.62 + 0.33 * clamp((away - 10) / 20, 0, 1));
        root.visible = shown && material.opacity > 0.02;
        mark.material.opacity = 0.9 * clamp((away - 14) / 8, 0, 1);
        mark.visible = mark.material.opacity > 0;
        mark.scale.setScalar(away * 0.027);
        mark.position.y = 1.7 + away * 0.019;
      }
      root.updateMatrixWorld(true);
      if (ghost) return;

      // Project onto the road plane through the contact point.
      const sun = pose.sun;
      const n = lift; // road normal (no lean)
      const lx = sun.x, ly = sun.y, lz = sun.z;
      const nx = n.x, ny = n.y, nz = n.z;
      const p = pose.position;
      const w = -(nx * p.x + ny * p.y + nz * p.z) - 0.012;
      const dot = nx * lx + ny * ly + nz * lz;
      if (low) {
        // An oval under the bike, nudged down-sun.
        const m = shadowRoot.children[0];
        tmp.set(-lx, 0, -lz).multiplyScalar(0.25);
        q.setFromRotationMatrix(basis);
        m.matrix.compose(tmp2.copy(p).addScaledVector(n, 0.012).add(tmp), q, v(0.3, 1, 0.82));
      } else if (dot > 0.05) {
        flatten.set(
          dot - lx * nx, -lx * ny, -lx * nz, -lx * w,
          -ly * nx, dot - ly * ny, -ly * nz, -ly * w,
          -lz * nx, -lz * ny, dot - lz * nz, -lz * w,
          0, 0, 0, dot,
        );
        // Maps every point down-sun onto the plane n.x + w = 0.
        for (const [part, shade] of casters) {
          if (part.isSkinnedMesh) shade.matrix.copy(flatten);
          else shade.matrix.multiplyMatrices(flatten, part.matrixWorld);
        }
      }
      shadowRoot.visible = shown && (low || dot > 0.05);
    }

    function setVisible(on) {
      shown = on;
      root.visible = on;
      if (!on) shadowRoot.visible = false;
    }

    function dispose() {
      scene.remove(root);
      scene.remove(shadowRoot);
      detailed?.dispose();
      material.dispose();
      depth?.dispose();
      mark?.material.dispose();
      riders.delete(instance);
    }
    const instance = {
      root,
      shadow: shadowRoot,
      update,
      setVisible,
      setColor(hex) {
        material.userData.kit.value.set(hex);
      },
      dress,
      dispose,
    };
    riders.add(instance);
    if (figure) dress();
    return instance;
  }

  return {
    spawn,
    // Objects to hide while a scene renders its own sun-depth atlas.
    get objects() {
      return [...riders].flatMap((r) => [r.root, r.shadow]);
    },
    dispose() {
      gone = true;
      for (const r of [...riders]) r.dispose();
      for (const g of [...Object.values(geometry), ...Object.values(figure?.parts || {})]) g.dispose();
      blobGeometry?.dispose();
      darken.dispose();
    },
  };
}

export const riderSize = { wheel: WHEEL, eye: 1.45, length: 1.75 };
// A ghost rides this far to the left of the rider's line, so that the two can pass each other.
export const PASSING = 0.85;
