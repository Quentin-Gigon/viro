import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import * as THREE from '../studio/vendor/three.module.js';
import { createRiders } from '../studio/rider.mjs';
import { createRig, nextView, normalView, viewForKey, turnRate, defaultView } from '../studio/camera.mjs';
import { decodeGround, rideAt } from '../studio/field/geometry.mjs';

const sun = new THREE.Vector3(-0.5, 0.6, 0.5).normalize();
const ride = (r, extra = {}) =>
  r.update({
    position: new THREE.Vector3(0, 0, 0),
    forward: new THREE.Vector3(0, 0, -1),
    turn: 0,
    speed: 8,
    cadence: 90,
    dt: 1 / 60,
    sun,
    ...extra,
  });

test('views cycle, map to number keys and fall back to the chase view', () => {
  assert.equal(defaultView, 'follow');
  assert.equal(nextView('follow'), 'first');
  assert.equal(nextView('drone'), 'follow');
  assert.equal(nextView('nonsense'), 'first');
  assert.equal(normalView(undefined), 'follow');
  assert.equal(viewForKey('2'), 'first');
  assert.equal(viewForKey('9'), null);
});

test('rider stands on the road with both tyres at the contact plane, at any detail', () => {
  for (const low of [false, true]) {
    const scene = new THREE.Scene();
    const kit = createRiders(scene, { low });
    const r = kit.spawn({ color: 0x2255ff });
    for (let i = 0; i < 30; i++) ride(r);
    const box = new THREE.Box3().setFromObject(r.root, true);
    assert.ok(Math.abs(box.min.y) < 0.01, `tyres touch the road (${box.min.y})`);
    assert.ok(box.max.y > 1.5 && box.max.y < 1.65, `helmet height ${box.max.y}`);
    assert.ok(box.max.z - box.min.z > 1.6 && box.max.z - box.min.z < 1.9, 'bike length');
    let meshes = 0;
    r.root.traverse((o) => (meshes += o.isMesh ? 1 : 0));
    assert.ok(meshes <= 10, `${meshes} draw calls`);
    kit.dispose();
  }
});

test('the front view shows a face between the helmet and the jersey, at any detail', () => {
  const skin = new THREE.Color(0xd9a57f);
  for (const low of [false, true]) {
    const scene = new THREE.Scene();
    const kit = createRiders(scene, { low });
    const r = kit.spawn();
    ride(r);
    const body = r.root.children[0].children[0]; // the frame and everything above the hips
    const { color, kit: coloured } = body.geometry.attributes;
    const camera = new THREE.Vector3(0.15, 1.4, -5.4);
    const seen = { face: 0, helmet: 0, rest: 0 };
    let brow = 0, chin = 9;
    for (let y = 1.3; y < 1.65; y += 0.006) {
      for (let x = -0.1; x < 0.1; x += 0.006) {
        const way = new THREE.Vector3(x, y, -0.44).sub(camera).normalize();
        const [hit] = new THREE.Raycaster(camera, way).intersectObject(body);
        if (!hit) continue;
        const i = hit.face.a, bare = Math.abs(color.getX(i) - skin.r) + Math.abs(color.getZ(i) - skin.b) < 0.01;
        if (bare) {
          seen.face++;
          brow = Math.max(brow, hit.point.y);
          chin = Math.min(chin, hit.point.y);
        } else if (coloured.getX(i) && hit.point.y > 1.5) seen.helmet++;
        else seen.rest++;
      }
    }
    assert.ok(seen.face > 0.8 * seen.helmet, `more helmet than face: ${JSON.stringify(seen)}`);
    assert.ok(brow > 1.5 && chin < 1.38, `the face runs from ${chin.toFixed(2)} to ${brow.toFixed(2)} m`);
    kit.dispose();
  }
});

test('instances share geometry and differ only by kit colour', () => {
  const kit = createRiders(new THREE.Scene(), {});
  const a = kit.spawn({ color: 0xff0000 }), b = kit.spawn({ color: 0x00ff00 });
  const meshes = (r) => { const list = []; r.root.traverse((o) => o.isMesh && list.push(o)); return list; };
  meshes(a).forEach((m, i) => assert.equal(m.geometry, meshes(b)[i].geometry));
  assert.notEqual(meshes(a)[0].material, meshes(b)[0].material);
  assert.equal(kit.objects.length, 4);
  a.dispose();
  assert.equal(kit.objects.length, 2);
  kit.dispose();
});

test('legs and wheels stop when the rider stops, and freewheel while coasting', () => {
  const kit = createRiders(new THREE.Scene(), {});
  const r = kit.spawn();
  const crank = () => r.root.children[0].children[3].rotation.x;
  const wheel = () => r.root.children[0].children[1].rotation.x;
  for (let i = 0; i < 120; i++) ride(r, { speed: 0, cadence: 0 });
  const c0 = crank(), w0 = wheel();
  ride(r, { speed: 0, cadence: 0 });
  assert.equal(crank(), c0);
  assert.equal(wheel(), w0);
  for (let i = 0; i < 120; i++) ride(r, { speed: 9, cadence: 0 });
  const c1 = crank();
  ride(r, { speed: 9, cadence: 0 });
  assert.equal(crank(), c1, 'cranks still while coasting');
  assert.notEqual(wheel(), w0, 'wheels turn while coasting');
  kit.dispose();
});

test('the bike leans into a right-hand bend', () => {
  const kit = createRiders(new THREE.Scene(), {});
  const r = kit.spawn();
  for (let i = 0; i < 200; i++) ride(r, { speed: 12, turn: 1 / 30 });
  const top = new THREE.Vector3(0, 1.4, 0).applyQuaternion(r.root.quaternion);
  assert.ok(top.x > 0.1, `head leans right (${top.x})`);
  kit.dispose();
});

test('turn rate is positive for right-hand bends', () => {
  const k = turnRate({ x: 0, z: 0 }, { x: 0, z: -4 }, { x: 0.5, z: -8 });
  assert.ok(k > 0);
});

test('chase camera sits behind and above the rider; Reduce Motion cuts between views', () => {
  const rig = createRig();
  const rider = { x: 10, y: 5, z: -20, heading: { x: 0, z: -1 } };
  const eye = { position: { x: 10, y: 6.5, z: -20 }, target: { x: 10, y: 6.5, z: -21 }, roll: 0 };
  const a = rig.place('follow', rider, eye, { dt: 0.016 });
  assert.ok(a.position.z > rider.z + 3 && a.position.y > rider.y + 1.5);
  const b = rig.place('first', rider, eye, { dt: 0.016 });
  assert.notDeepEqual(b.position, eye.position, 'swoops by default');
  const c = rig.place('front', rider, eye, { dt: 0.016, reduced: true });
  assert.ok(c.position.z < rider.z - 4, 'cut straight to the front view');
  const floor = () => 50;
  const d = rig.place('side', rider, eye, { dt: 0.016, reduced: true, floor });
  assert.ok(d.position.y >= 50.7, 'camera never goes under the terrain');
});

test('the drone turns early, so the road stays in its picture on the sharp corners of Zürich', () => {
  const file = readFileSync(new URL('../studio/field/zurich/ground.bin', import.meta.url));
  const raw = gunzipSync(file);
  const field = decodeGround(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), 'zurich');
  const angle = (from, to) => Math.atan2(to.x - from.x, from.z - to.z);
  const apart = (a, b) => (Math.abs(Math.atan2(Math.sin(a - b), Math.cos(a - b))) * 180) / Math.PI;
  const eye = { position: { x: 0, y: 0, z: 0 }, target: { x: 0, y: 0, z: -1 }, roll: 0 };
  for (const speed of [3, 8, 14]) {
    for (const corner of [441, 2529, 9066, 9127, 12460]) {
      const rig = createRig();
      let last = null;
      for (let d = corner - 90; d < corner + 40; d += speed / 60) {
        const road = (m) => rideAt(field, d + m);
        const { position, target } = rig.place('drone', road(0), eye, { dt: 1 / 60, road, speed });
        const way = angle(position, target), at = `at ${d.toFixed(0)} m and ${speed} m/s`;
        // Half of a 16:10 picture is 40 degrees wide.
        assert.ok(apart(angle(position, road(15)), way) < 30, `the road leaves the picture ${at}`);
        if (last != null) assert.ok(apart(way, last) * 60 < 75, `the drone whips round ${at}`);
        last = way;
      }
    }
  }
});

test('the camera ducks under a bridge with the rider and goes back up after it, without a jump', () => {
  // A bridge across the road, 50 m on: 5 to 8 m high and 3 m deep.
  const low = [-20, 5, -53], high = [20, 8, -50];
  const clear = (from, to) => {
    let enter = 0, leave = 1;
    [from.x, from.y, from.z].forEach((start, i) => {
      const way = [to.x, to.y, to.z][i] - start;
      const [a, b] = way ? [(low[i] - start) / way, (high[i] - start) / way].sort((p, q) => p - q) : start > low[i] && start < high[i] ? [0, 1] : [2, -1];
      enter = Math.max(enter, a);
      leave = Math.min(leave, b);
    });
    return enter < leave ? enter * 0.97 : 1;
  };
  const eye = { position: { x: 0, y: 1.6, z: 0 }, target: { x: 0, y: 1.6, z: -1 }, roll: 0 };
  for (const speed of [3, 8, 14]) {
    const rig = createRig(), free = createRig();
    let nearest = Infinity, last = null, usual, away;
    for (let z = 0; z > -110; z -= speed / 60) {
      const rider = { x: 0, y: 0, z, heading: { x: 0, z: -1 } };
      const { position: p } = rig.place('drone', rider, eye, { dt: 1 / 60, clear });
      const inside = p.y > low[1] && p.y < high[1] && p.z > low[2] && p.z < high[2];
      assert.ok(!inside, `inside the bridge with the rider at ${z.toFixed(1)}`);
      assert.equal(clear({ x: 0, y: 1.3, z }, p), 1, `behind the bridge with the rider at ${z.toFixed(1)}`);
      away = p.z - z;
      if (last != null) assert.ok(Math.abs(away - last) < 0.035 * speed, `${(away - last).toFixed(2)} m in a frame at ${speed} m/s`);
      last = away;
      nearest = Math.min(nearest, away);
      usual = free.place('drone', rider, eye, { dt: 1 / 60 }).position.z - z;
    }
    assert.ok(nearest < 6.5 && nearest > 2, `came as close as ${nearest.toFixed(1)} m`);
    assert.ok(Math.abs(away - usual) < 1e-9, 'back in its usual place');
  }
  // The rider's own eyes are never moved.
  const rig = createRig();
  assert.equal(rig.place('first', { x: 0, y: 0, z: 0, heading: { x: 0, z: -1 } }, eye, { dt: 0.016, clear: () => 0 }), eye);
});
