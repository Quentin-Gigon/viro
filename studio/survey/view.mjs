/**
 * The real landscape along a course, built from survey data and drawn where the rider is.
 * It knows nothing about sensors, workouts or trainer commands.
 */
import * as THREE from '../vendor/three.module.js';
import { eyeAt, rideAt } from '../field/geometry.mjs';
import { createRig } from '../camera.mjs';
import { createPrograms } from '../programs.mjs';
import { createRiders, PASSING } from '../rider.mjs';
import { casting, createLight, SUN } from './light.mjs';
import { createMatter } from './matter.mjs';
import { createLook } from './ground.mjs';
import { createLand } from './land.mjs';
import { createLava } from './lava.mjs';
import { createPace } from './pace.mjs';
import { createGrass, createPlan } from './grass.mjs';
import { createHouses } from './houses.mjs';
import { createLane, createVerge } from './lane.mjs';
import { createRoad, CROWN, loadRoad } from './road.mjs';
import { createShadow } from './shadow.mjs';
import { createThings, loadThings } from './things.mjs';
import { createStones } from './stones.mjs';
import { createTrees } from './trees.mjs';
import { createVines } from './vines.mjs';
import { createWalls } from './walls.mjs';

async function loadField(profile, low) {
  const folder = new URL(`./${profile.id}/`, import.meta.url);
  const reply = await fetch(new URL('course.json', folder));
  if (!reply.ok) throw Error('No survey landscape for this course');
  const course = await reply.json();
  if (course.format !== 1 || course.id !== profile.id || Math.abs(course.length - profile.length) > 0.5) throw Error('Landscape does not fit the course');
  const [road, things] = await Promise.all([loadRoad(new URL('road.bin', folder), course.nodes, low), loadThings(new URL('things.bin', folder))]);
  const beside = createLane(road.track, course.nodes, course.length);
  return { course, folder, road, things, field: { info: course, track: road.track, oneWay: profile.oneWay, beside, crown: CROWN } };
}

/** How the rider stands in the shade of trees and houses, and what colour the rider's own shadow has on the road. */
function riderLight({ direct, skylight, castMap, castFrom, castWide }) {
  const uniforms = { castMap, castFrom, castWide };
  const glsl = (name, off) => `${casting}
float ${name}(vec3 world){vec2 s=past(world-cameraPosition,vec3(0.,${off},0.));return s.y*(1.-s.x);}`;
  const display = (v) => (v < 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);
  // What is left of a grey road without the sun.
  const tint = ['x', 'y', 'z'].map((k) => display(0.3 * skylight.value[k]) / display(0.3 * (direct.value[k] + skylight.value[k])));
  return { shadow: tint, shade: { uniforms, tint, glsl: glsl('sceneShade', '1.2') }, ground: { uniforms, tint, glsl: glsl('groundShade', '1.') } };
}

export async function createSurvey(canvas, { profile, quality, view }) {
  const low = quality === 'low';
  const { course, folder, field, road: data, things: known } = await loadField(profile, low);
  // Leaves write how much of a pixel they cover as its alpha. The canvas itself must stay opaque.
  const powerPreference = low ? 'low-power' : 'high-performance';
  const context = canvas.getContext('webgl2', { alpha: false, antialias: true, depth: true, stencil: true, powerPreference });
  if (!context) throw Error('The landscape needs WebGL 2');
  const renderer = new THREE.WebGLRenderer({ canvas, context, antialias: true, powerPreference });
  renderer.autoClear = false;
  const programs = createPrograms(renderer);
  const sun = course.sun ? new THREE.Vector3(...course.sun).normalize() : SUN;
  const light = await createLight({ mist: course.mist, wind: course.wind, sun, low });
  // Far land is drawn first with its own depth range. One range from the handlebar to the horizon would flicker.
  const near = new THREE.Scene(), far = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(55, 1, 0.145, 14000), distant = new THREE.PerspectiveCamera(55, 1, 900, 220000);
  far.add(light.dome);
  const sunlight = new THREE.DirectionalLight(0xffefd9, 2.26);
  sunlight.position.copy(sun);
  const skylight = new THREE.HemisphereLight(0xe6f2ff, 0xb8b1a4, 1.84);
  near.add(sunlight, skylight);
  const matter = await createMatter({ renderer, low });
  const look = createLook({ uniforms: light.uniforms, matter, renderer, low, pale: data.header.grey });
  const shadow = createShadow({ renderer, programs, uniforms: light.uniforms, low });
  const standing = { scene: near, casters: shadow.casters, uniforms: light.uniforms, matter, renderer, programs, low };
  const verge = createVerge(field.track, course.nodes, course.length);
  const trees = await createTrees({ ...standing, library: course.plants, verge }), houses = createHouses(standing), stones = createStones(standing), vines = createVines(standing), walls = createWalls(standing);
  const plan = createPlan({ renderer, programs, low }), grass = createGrass({ scene: near, uniforms: light.uniforms, plan, low, dry: course.plants === 'island' });
  const land = createLand({ course, folder, look, scenes: { near, far }, renderer, low, trees, houses, stones, vines, walls, plan, touched: shadow.touch });
  const lava = course.plants === 'island' ? createLava({ ...standing, kindAt: land.kindAt, heightAt: land.heightAt, verge }) : null;
  const road = createRoad({ scene: near, field, data, uniforms: light.uniforms, matter, renderer, low, plan });
  const things = createThings({ ...standing, data: known });
  const riders = createRiders(near, { low, ...riderLight(light.uniforms) });
  const rider = riders.spawn({ color: 0xd52b1e }), ghost = riders.spawn({ ghost: true });
  const rig = createRig();
  /** Everything that belongs round a place, before it is shown. */
  async function ready(x, z) {
    await land.settle(x, z);
    houses.update(x, z, true);
    await programs.rehearse(vines.paint);
    vines.update({ x, z }, land.heightAt, true);
    walls.update(x, z, true);
    lava?.update(x, z, true);
    road.update(x, z, canvas.width, canvas.height, true);
    things.update(x, z, canvas.width, canvas.height, true);
    shadow.touch();
  }
  let dead = false;
  /** Gives the graphics card everything back. */
  function dispose() {
    if (dead) return;
    dead = true;
    for (const part of [land, trees, houses, stones, vines, walls, lava, things, shadow, grass, plan, road, riders, light, matter]) part?.dispose();
    near.clear();
    far.clear();
    const gl = renderer.getContext();
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    renderer.resetState();
    renderer.dispose();
  }
  // Eyes get used to the shade of a gorge or a wood, but not at once.
  const bright = (v) => 0.3 * v.x + 0.6 * v.y + 0.1 * v.z, open = light.uniforms.exposure.value;
  const ofSun = bright(light.uniforms.direct.value), ofSky = bright(light.uniforms.skylight.value);
  function adapt(d, dt) {
    let sum = 0;
    for (const [ahead, share] of [[0, 0.4], [15, 0.3], [40, 0.3]]) {
      const at = road.lightAt(d + ahead);
      sum += share * (ofSun * at.sun + ofSky * (0.3 + 0.7 * at.sky));
    }
    const wanted = open * Math.min(1.6, Math.max(1, (0.7 / sum) ** 0.4)), e = light.uniforms.exposure;
    e.value += (wanted - e.value) * (dt ? 1 - Math.exp(-dt / 1.5) : 1);
    const here = road.lightAt(d);
    sunlight.intensity = 2.26 * here.land * (e.value / open);
    skylight.intensity = 1.84 * (0.3 + 0.7 * here.sky) * (e.value / open);
  }

  const pace = createPace();
  let w = 0, h = 0, scale = 0, clock = 0, share = 1;
  function paint(frame) {
    if (dead) return;
    const width = canvas.clientWidth || 1, height = canvas.clientHeight || 1, ratio = width / height;
    const next = Math.min(globalThis.devicePixelRatio || 1, low ? 1.45 : 1.8, Math.sqrt((low ? 970000 : 2360000) / (width * height))) * share;
    if (width !== w || height !== h || scale !== next) {
      w = width;
      h = height;
      scale = next;
      renderer.setSize(Math.max(1, Math.floor(w * scale)), Math.max(1, Math.floor(h * scale)), false);
      for (const c of [camera, distant]) {
        c.aspect = ratio;
        c.fov = Math.min(78, Math.max(36, (2 * Math.atan(1.055 / Math.max(1.3, ratio)) * 180) / Math.PI));
        c.updateProjectionMatrix();
      }
    }
    const ridden = Math.max(0, Number.isFinite(frame.distance) ? frame.distance : 0);
    const now = performance.now(), dt = clock ? Math.min(0.1, (now - clock) / 1000) : 0;
    clock = now;
    if (!frame.still && dt > 0) share = pace(dt);
    const p = eyeAt(field, ridden, frame.speed || 0, frame.reducedMotion), bike = rideAt(field, ridden);
    const c = Math.cos(frame.look || 0), s = Math.sin(frame.look || 0); // pictures may look aside, by an angle to the right
    const eye = { position: { x: p.x, y: p.y, z: p.z }, target: { x: p.x + p.dx * c - p.dz * s, y: p.y + p.dy, z: p.z + p.dz * c + p.dx * s }, roll: p.roll };
    const shot = rig.place(frame.view || 'first', bike, eye, {
      dt, reduced: frame.reducedMotion || frame.still, floor: land.heightAt, aspect: ratio, fov: camera.fov,
      road: (m) => rideAt(field, ridden + m), speed: frame.speed,
    });
    camera.position.set(shot.position.x, shot.position.y, shot.position.z);
    camera.lookAt(shot.target.x, shot.target.y, shot.target.z);
    if (shot.roll) camera.rotateZ(shot.roll);
    camera.updateMatrixWorld();
    distant.position.copy(camera.position);
    distant.quaternion.copy(camera.quaternion);
    distant.updateMatrixWorld();
    const hx = bike.x + bike.heading.x * 0.35 - camera.position.x, hy = bike.y + 1.45 - camera.position.y, hz = bike.z + bike.heading.z * 0.35 - camera.position.z;
    rider.setVisible(hx * hx + hy * hy + hz * hz > 0.55);
    rider.update({ position: bike, forward: bike.forward, turn: bike.turn, speed: frame.speed, cadence: frame.cadence, coasting: frame.coasting, dt, sun });
    const other = frame.ghost, at = other && rideAt(field, other.distance, PASSING);
    ghost.setVisible(!!at && Math.hypot(at.x - bike.x, at.z - bike.z) < 400);
    if (ghost.root.visible) ghost.update({ ...other, position: at, forward: at.forward, turn: at.turn, dt, sun, camera: camera.position });
    light.uniforms.seconds.value = frame.reducedMotion ? 0 : frame.time || 0;
    adapt(ridden, frame.still ? 0 : dt);
    land.update(bike.x, bike.z);
    road.update(bike.x, bike.z, canvas.width, canvas.height);
    trees.update(camera.position.x, bike.y, camera.position.z, ridden);
    if (stones.update(bike.x, bike.z)) shadow.touch();
    if (houses.update(bike.x, bike.z)) shadow.touch();
    if (vines.update(camera.position, land.heightAt)) shadow.touch();
    if (walls.update(bike.x, bike.z)) shadow.touch();
    if (lava?.update(bike.x, bike.z)) shadow.touch();
    if (things.update(bike.x, bike.z, canvas.width, canvas.height)) shadow.touch();
    shadow.update(bike.x, bike.y, bike.z, bike.heading);
    // The grass grows round the camera. Its pictures of the ground lie a little ahead.
    const back = camera.matrixWorld.elements, far_ = Math.hypot(back[8], back[10]) || 1;
    plan.update(camera.position.x, bike.y, camera.position.z, { x: -back[8] / far_, z: -back[10] / far_ });
    grass.update(camera, bike.y);
    renderer.clear();
    programs.draw(far, distant);
    renderer.clearDepth();
    programs.draw(near, camera);
  }

  /** Everything round a place on the course, so that the next picture there is whole. */
  async function settle(ridden) {
    const p = eyeAt(field, Math.max(0, ridden));
    await ready(p.x, p.z);
    await programs.rehearse(() => paint({ distance: ridden, view, still: true }));
  }
  await settle(0).catch((e) => {
    dispose(); // the drawn scenery comes instead, on the same canvas
    throw e;
  });

  return {
    /** Returns false while something in the picture is not ready to be drawn. */
    render: (frame = {}) => programs.whole(() => paint(frame)),
    settle,
    info: renderer.info,
    /** Everything that is drawn, for measuring what it costs. */
    parts() {
      const out = [];
      near.traverse((o) => o.isMesh && out.push(o));
      return out;
    },
    dispose,
  };
}
