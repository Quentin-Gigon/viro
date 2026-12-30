import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { gunzipSync } from 'node:zlib';
import * as THREE from '../studio/vendor/three.module.js';
import { loadBuildings } from '../studio/field/buildings.mjs';
import { decodeGround, eyeAt, rideAt, surfaceHeight } from '../studio/field/geometry.mjs';
import { createRig } from '../studio/camera.mjs';

// Reference points on measured roofs near the ends of each corridor, LV95 / LN02.
const courses = {
  alpine: [248, [2681539.48, 1161439.53, 1549.34], [2674864.54, 1158421.13, 2437.77]],
  buchenegg: [520, [2681920.12, 1239450.33, 508.08], [2680870.01, 1238948.38, 796.10]],
  zurich: [1667, [2683228.06, 1246717.79, 410.93], [2686201.89, 1241571.48, 412.04]],
};

async function localFactory(t, id) {
  const file = new URL('../studio/field/' + id + '/buildings.bin', import.meta.url);
  const data = await readFile(file);
  assert.ok(data.length < 2_000_000);
  assert.equal(data.readUInt32LE(4), courses[id][0]);
  const request = t.mock.method(globalThis, 'fetch', async url => {
    assert.equal(url.href, file.href);
    return new Response(data);
  });
  const create = await loadBuildings(id);
  assert.equal(request.mock.callCount(), 1);
  return create;
}

for (const [id, [, start, end]] of Object.entries(courses)) {
  test(id + ' places real roofs, culls on seeks and frees the scene', async t => {
    const create = await localFactory(t, id);
    const east = Math.floor(start[0]), north = Math.floor(start[1]);
    const scene = new THREE.Scene();
    for (const low of [true, false]) {
      const { update, dispose } = create({ scene, east, north, low, heightAt: () => NaN });
      const root = scene.children[0];
      assert.equal(root.children.length, 0);
      for (const [e, n, h] of [start, end]) {
        update(e, n);
        const meshes = root.children.filter(m => m.visible);
        assert.ok(meshes.length && meshes.length < 80);
        let found = false;
        for (const mesh of meshes) {
          const { position, normal, plane } = mesh.geometry.attributes;
          assert.equal(normal.count, position.count);
          assert.ok(Number.isFinite(mesh.geometry.boundingSphere.radius));
          for (let i = 0; i < normal.count; i += 3) {
            assert.ok(Math.hypot(normal.getX(i), normal.getY(i), normal.getZ(i)) > .98);
          }
          for (let i = 0; i < position.count; i++) {
            if (plane.getW(i) >= 0) continue;
            if (Math.abs(position.getX(i) - (e - east)) < .01 &&
                Math.abs(position.getY(i) - h) < .01 &&
                Math.abs(position.getZ(i) - (north - n)) < .01) {
              found = true;
              break;
            }
          }
        }
        assert.ok(found, 'missing measured roof at ' + [e, n, h]);
        const mesh = meshes[0];
        let released = 0;
        mesh.geometry.addEventListener('dispose', () => released++);
        update(e + 1, n + 1);
        assert.ok(root.children.includes(mesh));
        update(e + 30000, n + 30000);
        assert.equal(root.children.length, 0);
        assert.equal(released, 1);
      }
      update(start[0], start[1]);
      let disposed = 0;
      root.children[0].material.addEventListener('dispose', () => disposed++);
      dispose();
      dispose();
      update(start[0], start[1]);
      assert.equal(disposed, 1);
      assert.equal(scene.children.length, 0);
    }
  });
}

test('Zürich stays clear at rider height and retains the elevated span at Tiefenbrunnen', async t => {
  const create = await localFactory(t, 'zurich');
  const east = 2685000, north = 1244000, scene = new THREE.Scene();
  const layer = create({ scene, east, north, heightAt: () => 408, low: true });
  function overhead(e, n, h) {
    layer.update(e, n);
    const eye = new THREE.Vector3(e - east, h, north - n);
    const ray = new THREE.Raycaster(eye, new THREE.Vector3(0, 1, 0), 0, 12);
    return ray.intersectObject(scene, true);
  }
  assert.equal(overhead(2684794.656, 1244933.432, 409.252).length, 0);
  const hits = overhead(2684791.58, 1245112.24, 409.785);
  assert.ok(hits[0].distance > 4.1 && hits[0].distance < 4.4);
  layer.dispose();
});

// Where a camera in its usual place would enter a building or lose the rider behind one.
for (const [id, view, from, to, aspect] of [
  ['zurich', 'drone', 10380, 10440, 1.6],
  ['buchenegg', 'front', 850, 890, 1.6],
  ['buchenegg', 'front', 850, 890, .5],
]) {
  test(`the ${view} camera on ${id} stays out of the houses at ${aspect}:1`, async t => {
    const packed = gunzipSync(await readFile(new URL('../studio/field/' + id + '/ground.bin', import.meta.url)));
    const field = decodeGround(packed.buffer.slice(packed.byteOffset, packed.byteOffset + packed.byteLength), id);
    field.oneWay = id !== 'zurich';
    const { east, north } = field.info, heightAt = surfaceHeight(field);
    const town = (await localFactory(t, id))({ scene: new THREE.Scene(), east, north, heightAt, low: true });
    const floor = (x, z) => heightAt(east + x, north - z);
    const usual = createRig(), rig = createRig();
    let blocked = 0;
    for (let ridden = from; ridden < to; ridden += 8 / 60) {
      const eye = eyeAt(field, ridden, 8, true), rider = rideAt(field, ridden);
      const pose = { position: eye, target: { x: eye.x + eye.dx, y: eye.y + eye.dy, z: eye.z + eye.dz } };
      const options = { dt: 1 / 60, floor, aspect, fov: 55 };
      town.update(east + rider.x, north - rider.z);
      const seen = ({ position }) => town.clear({ x: rider.x, y: rider.y + 1.3, z: rider.z }, position);
      if (seen(usual.place(view, rider, pose, options)) < 1) blocked++;
      const free = seen(rig.place(view, rider, pose, { ...options, clear: town.clear }));
      assert.ok(free > .999, `${Math.round(ridden)} m: only ${free.toFixed(2)} of the way is free`);
    }
    assert.ok(blocked > 5, 'the usual place is fine here, so this shows nothing');
    town.dispose();
  });
}

test('unknown courses and damaged inputs do not create substitute buildings', async t => {
  const request = t.mock.method(globalThis, 'fetch', async () => new Response(new ArrayBuffer(8)));
  await assert.rejects(loadBuildings('../alpine'), /No mapped buildings/);
  assert.equal(request.mock.callCount(), 0);
  await assert.rejects(loadBuildings('alpine'), /Invalid building data/);
});
