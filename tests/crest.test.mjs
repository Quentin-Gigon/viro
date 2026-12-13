import test from 'node:test';
import assert from 'node:assert/strict';
import { course, crest } from '../studio/routes.mjs';

// 2 km flat, 3 km at 6 %, 1 km down, then rollers of 5 m.
const points = [];
for (let x = 0; x <= 8000; x += 50) {
  const y =
    x <= 2000 ? 400 : x <= 5000 ? 400 + (x - 2000) * 0.06 : x <= 6000 ? 580 - (x - 5000) * 0.05 : 530 + 5 * Math.sin(x / 80);
  points.push([x, y, 47 + x / 1e6, 8.5]);
}
const route = course({ id: 'test', name: 'Test', points });

test('reports distance and height to the next summit', () => {
  const top = crest(route, 2500);
  assert.equal(Math.round(top.meters), 2500);
  assert.equal(Math.round(top.rise), 150);
});
test('counts the flat approach when a climb follows', () => {
  const top = crest(route, 0);
  assert.equal(Math.round(top.meters), 5000);
  assert.equal(Math.round(top.rise), 180);
});
test('stays quiet near the top, on descents and over rollers', () => {
  assert.equal(crest(route, 4950), null);
  assert.equal(crest(route, 5500), null);
  assert.equal(crest(route, 6500), null);
});
