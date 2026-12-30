import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import * as THREE from '../studio/vendor/three.module.js';
import { bestRide, Ghost } from '../studio/ghost.mjs';
import { Session } from '../studio/session.mjs';
import { course } from '../studio/routes.mjs';
import { createRiders, PASSING } from '../studio/rider.mjs';
import { decodeGround, center, onRoad, rideAt } from '../studio/field/geometry.mjs';

const loop = { id: 'zurich', length: 10000, oneWay: false };
const climb = { id: 'alpine', length: 10000, oneWay: true };
// A saved ride made of stretches [metres, seconds], each at a steady speed.
function saved(id, route, ...stretches) {
  const samples = [];
  let distance = 0;
  for (const [metres, seconds] of stretches)
    for (let i = 0; i < seconds; i++) {
      distance += metres / seconds;
      samples.push({ t: samples.length + 1, distance, speed: metres / seconds, rpm: 85, watts: 200 });
    }
  return { id, route: route.id, distance, elapsed: samples.length, samples };
}
async function choose(route, rides) {
  const opened = [];
  const ghost = await bestRide(route, rides, async (id) => {
    opened.push(id);
    return rides.find((r) => r.id === id);
  });
  const length = ghost?.points.length - 1;
  return { ghost, opened, best: rides.filter((r) => r.samples.length === length).map((r) => r.id) };
}

test('the best ride is the quickest over the whole course, not the one with the highest average speed', async () => {
  const sprint = saved('sprint', loop, [1000, 70]),
    steady = saved('steady', loop, [10000, 1400]),
    twoLaps = saved('two-laps', loop, [10000, 1250], [10000, 1700]),
    elsewhere = saved('elsewhere', climb, [10000, 900]);
  const { best } = await choose(loop, [sprint, steady, twoLaps, elsewhere]);
  assert.deepEqual(best, ['two-laps']);
});

test('on a climb the way back down does not make a ride look faster', async () => {
  const upAndDown = saved('up-and-down', climb, [10000, 2400], [10000, 800]),
    up = saved('up', climb, [10050, 2100]);
  assert.ok(upAndDown.distance / upAndDown.elapsed > up.distance / up.elapsed);
  assert.deepEqual((await choose(climb, [upAndDown, up])).best, ['up']);
});

test('until a ride reached the end, the quickest over most of the longest ride counts', async () => {
  const sprint = saved('sprint', loop, [1500, 100]),
    longest = saved('longest', loop, [8000, 1300]),
    brisk = saved('brisk', loop, [7000, 950]);
  assert.deepEqual((await choose(loop, [sprint, longest, brisk])).best, ['brisk']);
  // With nothing else to go by, a short ride will do. Less than a minute says nothing.
  assert.deepEqual((await choose(loop, [sprint])).best, ['sprint']);
  assert.equal((await choose(loop, [saved('tiny', loop, [300, 40])])).ghost, null);
  assert.equal((await choose(loop, [])).ghost, null);
});

test('a long history opens few rides, and one that will not open is left out', async () => {
  const many = Array.from({ length: 60 }, (_, i) => saved('lap-' + i, loop, [10000, 1300 + ((i * 7) % 60)]));
  const { best, opened } = await choose(loop, many);
  assert.deepEqual(best, ['lap-0']);
  assert.ok(opened.length <= 8, opened.length + ' rides opened');
  const rides = [saved('broken', loop, [10000, 1000]), saved('fine', loop, [10000, 1100])];
  const ghost = await bestRide(loop, rides, async (id) => {
    if (id === 'broken') throw new Error('offline');
    return rides[1];
  });
  assert.equal(ghost.points.length - 1, 1100);
});

test('the same ride again stays level with its ghost, to within a few centimetres', () => {
  const route = course(JSON.parse(readFileSync(new URL('../studio/routes/buchenegg.json', import.meta.url))));
  const open = { id: 'open', title: 'Open', steps: [] };
  const settings = { kg: 71, ftp: 213, hills: 35 };
  const power = (second) => (second % 90 < 12 ? 420 : second % 90 < 20 ? 60 : 210);
  const ride = (dt, each = () => {}) => {
    const run = new Session(open, route, 'terrain', 'trainer', settings);
    let clock = 0;
    while (run.elapsed < 900) {
      clock += dt;
      run.tick(dt, 1e12 + clock * 1000, { watts: power(Math.floor(run.elapsed)), rpm: 85, hr: null });
      assert.notEqual(run.phase, 'paused');
      each(run);
    }
    return run;
  };
  const ghost = new Ghost(ride(0.2).samples);
  let furthest = 0;
  ride(0.23, (run) => {
    const at = ghost.at(run.elapsed);
    if (at) furthest = Math.max(furthest, Math.abs(at.distance - run.distance));
  });
  assert.ok(furthest < 1.5, 'gap of ' + furthest.toFixed(2) + ' m'); // power changes land within one tick
  // The very same clock: only the interpolation between the seconds is left.
  furthest = 0;
  ride(0.2, (run) => (furthest = Math.max(furthest, Math.abs((ghost.at(run.elapsed)?.distance ?? run.distance) - run.distance))));
  assert.ok(furthest < 0.05, 'gap of ' + furthest.toFixed(3) + ' m');
});

test('a ghost starts at the line, never rolls back and is gone when its ride is over', () => {
  const ghost = new Ghost(saved('a', loop, [500, 60], [0, 5], [900, 70]).samples);
  assert.deepEqual(ghost.at(0), { time: 0, distance: 0, speed: 0, cadence: 85, coasting: false });
  let last = 0;
  for (let time = 0; time <= 135; time += 0.05) {
    const { distance } = ghost.at(Math.min(time, 135));
    assert.ok(distance >= last - 1e-9 && distance - last < 1.2, `${last} to ${distance} m at ${time.toFixed(2)} s`);
    last = distance;
  }
  assert.ok(Math.abs(last - 1400) < 1e-6);
  assert.equal(ghost.at(135.01), null);
  // Older rides may lack the speed, the cadence or a few seconds.
  const old = new Ghost([{ t: 1, distance: 5 }, { t: 2, distance: 12 }, { t: 5, distance: 33, watts: 0 }]);
  assert.equal(old.at(3.5).distance, 22.5);
  assert.equal(old.at(3.5).coasting, true);
  assert.equal(old.at(3.5).cadence ?? null, null);
});

test('a ghost rides beside the rider and always on the road', () => {
  for (const id of ['buchenegg', 'alpine', 'zurich']) {
    const packed = gunzipSync(readFileSync(new URL('../studio/field/' + id + '/ground.bin', import.meta.url)));
    const field = decodeGround(packed.buffer.slice(packed.byteOffset, packed.byteOffset + packed.byteLength), id);
    field.oneWay = id !== 'zurich';
    for (let ridden = 0; ridden < 2 * field.info.length; ridden += 7) {
      const rider = rideAt(field, ridden),
        ghost = rideAt(field, ridden, PASSING);
      const dx = ghost.x - rider.x,
        dz = ghost.z - rider.z;
      assert.ok(Math.abs(Math.hypot(dx, dz) - PASSING) < 1e-9);
      assert.ok(dx * rider.heading.z - dz * rider.heading.x > 0, 'on the left');
      assert.deepEqual([ghost.y, ghost.heading], [rider.y, rider.heading]);
      const { d } = onRoad(field, ridden),
        middle = center(field, d);
      const near = [-6, -4, -2, 0, 2, 4, 6].map((m) => center(field, Math.min(field.info.length, Math.max(0, d + m))));
      const off = Math.min(...near.map((p) => Math.hypot(ghost.x - p.x, ghost.z - p.z)));
      assert.ok(off < middle.width, `${id} at ${ridden} m: ${off.toFixed(2)} m from the middle of ${middle.width} m`);
    }
  }
});

test('the ghost is see-through beside the rider, clear of the camera and marked from afar', () => {
  const scene = new THREE.Scene(),
    kit = createRiders(scene, {});
  const ghost = kit.spawn({ ghost: true });
  const parts = [];
  ghost.root.traverse((o) => o.isMesh && parts.push(o));
  const mark = parts.find((o) => o.material.type === 'MeshBasicMaterial'),
    depth = parts.filter((o) => !o.material.colorWrite),
    body = parts.filter((o) => o !== mark && o.material.colorWrite);
  assert.equal(depth.length, body.length);
  // Both landscapes draw their sky at 99 or 100. The ghost comes after it, and its depth before its colour.
  assert.ok(depth.every((o) => o.renderOrder > 100 && o.material.transparent));
  assert.ok(body.every((o) => o.renderOrder > depth[0].renderOrder && o.material.transparent));
  assert.equal(ghost.shadow.children.length, 0, 'no shadow');
  const from = (metres) => {
    ghost.setVisible(true);
    ghost.update({
      position: new THREE.Vector3(0, 0, 0),
      forward: new THREE.Vector3(0, 0, -1),
      speed: 8,
      cadence: 80,
      dt: 1 / 60,
      sun: new THREE.Vector3(0, 1, 0),
      camera: new THREE.Vector3(0, 1, metres),
    });
    return { shown: ghost.root.visible, solid: body[0].material.opacity, mark: mark.visible, size: mark.scale.x };
  };
  assert.equal(from(1).shown, false);
  assert.ok(from(5).solid > 0.5 && from(5).solid < 0.7);
  assert.equal(from(5).mark, false);
  assert.ok(from(80).solid > 0.9 && from(80).mark);
  assert.ok(Math.abs(from(160).size / from(80).size - 2) < 1e-9, 'the mark keeps its size on the screen');
  ghost.setVisible(false);
  assert.equal(ghost.root.visible, false);
  kit.dispose();
  assert.equal(scene.children.length, 0);
});
