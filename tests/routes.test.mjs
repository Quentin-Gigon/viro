import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { ROADS, course, ownCourse } from '../studio/routes.mjs';
import { Session } from '../studio/session.mjs';
import { library } from '../studio/workouts.mjs';
import { landmarks } from '../studio/landmarks.mjs';

const at = (path) => new URL('../' + path, import.meta.url);
const text = (path) => readFileSync(at(path), 'utf8');
const load = (id) => course(JSON.parse(text('studio/routes/' + id + '.json')));
const names = (list) => [...list.matchAll(/"(\w+)"/g)].map((m) => m[1]);

test('every built-in course is known everywhere: its road, its pictures and both ride logs', () => {
  const known = [...ROADS, 'aurora', 'custom'];
  assert.deepEqual(names(/^COURSES = \(([^)]*)\)/m.exec(text('bridge/store.py'))[1]), known);
  assert.deepEqual(names(/static let courses = \[([^\]]*)\]/.exec(text('ios/Ride/RideStore.swift'))[1]), known);
  for (const id of ROADS) {
    assert.equal(load(id).id, id);
    assert.ok(existsSync(at(`studio/art/${id}.webp`)) && existsSync(at(`studio/art/${id}-small.webp`)), id + ' has a picture');
  }
});

test('an imported course has a key of its own, and the ride logs get "custom"', () => {
  const points = [[0, 500, 47.1, 8.1], [1000, 520, 47.105, 8.107], [2000, 510, 47.11, 8.115]];
  const own = ownCourse({ key: 'gpx-1a2b', name: 'Home', flat: false, points, added: 1 });
  assert.deepEqual([own.key, own.id, own.name, own.up, own.length], ['gpx-1a2b', 'custom', 'Home', 20, 2000]);
  assert.equal(new Session(library(200)[0], own, 'guided', 'trainer', { ftp: 200 }).record().route, 'custom');
  assert.equal(load('zurich').key, 'zurich');
});

test('road signs come one after the other along the course', () => {
  for (const id of ROADS) {
    const route = load(id),
      signs = landmarks(route);
    assert.ok(signs.length >= 4, id);
    signs.forEach(({ meters, name }, i) => assert.ok(meters > (signs[i - 1]?.meters ?? 0) && meters < route.length, id + ', ' + name));
  }
});

test('vineyards, villages, woods and lava along a course never overlap', () => {
  const drawn = ROADS.map(load).filter((r) => r.scenery);
  assert.equal(drawn.length, 6);
  const inOrder = (stretches, length, id) =>
    stretches
      .sort((a, b) => a[0] - b[0])
      .forEach(([from, to], i) => assert.ok(from >= (stretches[i - 1]?.[1] ?? 0) && to > from && to <= length, `${id} at ${from}`));
  // The road is cobbled, and the sea lies beside it, whatever else is there.
  const apart = ['cobbles', 'seaLeft', 'seaRight'];
  for (const { id, scenery, length, land } of drawn) {
    assert.ok(['lake', 'hills', 'alpine', 'volcanic'].includes(scenery), id);
    inOrder(Object.entries(land).flatMap(([kind, stretches]) => (apart.includes(kind) ? [] : stretches)), length, id);
    for (const kind of apart) inOrder(land[kind] ?? [], length, id + ', ' + kind);
  }
  // The old Gotthard road is cobbled from the Val Tremola to the top.
  assert.deepEqual(load('tremola').land.cobbles, [[6880, 12422.4]]);
});
