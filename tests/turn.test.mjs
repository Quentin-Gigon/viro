import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { course, crest, locate, place } from '../studio/routes.mjs';
import { coursePositions } from '../studio/export.mjs';
import { landmarks } from '../studio/landmarks.mjs';
import { center, decodeGround, eyeAt, onRoad, rideAt } from '../studio/field/geometry.mjs';
import { Session, RESTART_GRACE } from '../studio/session.mjs';

const file = (path) => readFileSync(new URL('../studio/' + path, import.meta.url));
const load = (id) => course(JSON.parse(file('routes/' + id + '.json')));
const climbs = ['buchenegg', 'alpine'];
const near = (a, b, within, message) => assert.ok(Math.abs(a - b) <= within, message + ': ' + a + ' and ' + b);
// 1 km that climbs 60 m, dips 40 m and climbs 40 m, from west to east. x in metres, 47° north.
const line = (gap) =>
  course({
    id: 'line',
    name: 'Line',
    points: Array.from({ length: 41 }, (_, i) => {
      const x = i * 25,
        y = x <= 500 ? x * 0.12 : x <= 750 ? 60 - (x - 500) * 0.16 : 20 + (x - 750) * 0.16;
      return [x, 400 + y, 47, 8 + (gap * i) / 40 / 76000];
    }),
  });

test('a course that ends elsewhere is ridden there and back, a loop starts again', () => {
  assert.ok(climbs.every((id) => load(id).oneWay));
  assert.equal(load('zurich').oneWay, false);
  assert.equal(line(1000).oneWay, true);
  assert.equal(line(200).oneWay, false); // a recorded loop that does not quite close
  const there = (d) => {
    const { lap, back, meters, left } = place({ length: 1000, oneWay: true }, d);
    return [lap, back, meters, left];
  };
  assert.deepEqual(there(0), [0, false, 0, 1000]);
  assert.deepEqual(there(990), [0, false, 990, 10]);
  assert.deepEqual(there(1010), [0, true, 990, 990]);
  assert.deepEqual(there(1990), [0, true, 10, 10]);
  assert.deepEqual(there(2000), [1, false, 0, 1000]);
  assert.deepEqual(there(3400), [1, true, 600, 600]);
  assert.deepEqual(place({ length: 1000 }, 3400), { lap: 3, back: false, meters: 400, left: 600, turn: Infinity });
});

test('the numbers run on through both turns: height, climbing, slope and the dot on the map', () => {
  for (const route of [...climbs.map(load), line(1000)]) {
    let prior = locate(route, 0);
    for (let d = 1; d < 4.5 * route.length; d++) {
      const here = locate(route, d),
        at = route.id + ' at ' + d;
      near(here.altitude, prior.altitude, 0.25, 'height, ' + at);
      assert.ok(here.ascent >= prior.ascent - 1e-9, 'climbing, ' + at);
      near(here.grade, prior.grade, 8.2, 'slope, ' + at);
      assert.ok(Math.hypot(here.mapX - prior.mapX, here.mapY - prior.mapY) < 0.5, 'map, ' + at);
      assert.ok(prior.left <= 1 || Math.abs(prior.left - here.left - 1) < 1e-6, 'way left, ' + at);
      prior = here;
    }
    const out = locate(route, 400),
      home = locate(route, 2 * route.length - 400);
    near(home.grade, -out.grade, 1e-6, 'the climb is a descent on the way back');
    near(home.altitude, out.altitude, 1e-6, 'same place, same height');
    // Every metre up on the way there and back, from the plain list of heights.
    const steps = route.points.slice(1).map((p, i) => Math.abs(p[1] - route.points[i][1]));
    near(locate(route, 2 * route.length).ascent, steps.reduce((a, b) => a + b, 0), 1e-6, 'climbing of a whole lap');
    assert.equal(locate(route, route.length).grade, 0); // across the road
  }
});

test('the next summit is found on the way back too', () => {
  const route = line(1000);
  const there = crest(route, 100),
    back = crest(route, 700, true);
  assert.deepEqual([there.meters, Math.round(there.rise)], [400, 48]);
  assert.deepEqual([back.meters, Math.round(back.rise)], [200, 32]);
  assert.equal(crest(route, 450, true), null); // down to the start
  assert.equal(crest(load('buchenegg'), 3000, true), null);
});

test('positions in ride files follow the road back instead of leaping to the start', () => {
  const route = load('buchenegg');
  const samples = Array.from({ length: 1700 }, (_, i) => ({ distance: i * 10 }));
  const metres = (a, b) => Math.hypot((a[0] - b[0]) * 111200, (a[1] - b[1]) * 111200 * Math.cos((47.3 * Math.PI) / 180));
  const at = coursePositions({ samples }, route);
  for (let i = 1; i < at.length; i++) assert.ok(metres(at[i], at[i - 1]) < 10.1, 'leap at ' + i * 10 + ' m');
  assert.ok(metres(at[384], route.points.at(-1).slice(2)) < 10); // the pass
  assert.ok(metres(at[769], route.points[0].slice(2)) < 10); // back in Adliswil
});

test('the signs on the way back name only the place where the course began', () => {
  const route = load('alpine');
  assert.deepEqual(landmarks(route, true), [{ meters: route.length - 38, name: 'Realp', caption: 'Furkastrasse' }]);
  assert.equal(landmarks(route).at(-1).caption, 'Passhöhe');
  assert.deepEqual(landmarks(line(1000), true), []);
});

test('the rider turns round between the lanes of the surveyed road and comes back on the other side', () => {
  const ends = { buchenegg: [1, 2, 3], alpine: [1, 2], zurich: [6427.7 / 12917.8, 1, 1 + 6427.7 / 12917.8] };
  for (const [id, turns] of Object.entries(ends)) {
    const raw = gunzipSync(file('field/' + id + '/ground.bin'));
    const field = decodeGround(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), id);
    const { length } = field.info;
    field.oneWay = load(id).oneWay;
    for (const turn of turns) {
      const step = 0.1;
      let prior = null,
        swing = 0;
      for (let s = turn * length - 40; s < turn * length + 40; s += step) {
        const { d } = onRoad(field, s),
          road = center(field, d),
          bike = rideAt(field, s),
          eye = eyeAt(field, s, 4),
          at = id + ' ' + (s - turn * length).toFixed(1) + ' m from turn ' + turn.toFixed(2);
        assert.ok(Math.hypot(bike.x - road.x, bike.z - road.z) < road.width, 'on the road, ' + at);
        near(bike.y, road.y, 0.05, 'on the surface, ' + at);
        if (prior) {
          assert.ok(Math.hypot(bike.x - prior.bike.x, bike.z - prior.bike.z) < 3.2 * step, 'a leap, ' + at);
          assert.ok(Math.hypot(eye.x - prior.eye.x, eye.z - prior.eye.z) < 3.2 * step, 'a leap of the eye, ' + at);
          near(bike.forward.y, prior.bike.forward.y, 0.02, 'tilt, ' + at);
          near(eye.dy, prior.eye.dy, 0.02, 'view up or down, ' + at);
          const { heading: h } = bike,
            { heading: g } = prior.bike;
          const angle = Math.atan2(g.x * h.z - g.z * h.x, g.x * h.x + g.z * h.z);
          assert.ok(Math.abs(angle) < 0.09, 'a snap to another heading, ' + at + ': ' + angle);
          swing += angle;
        }
        prior = { bike, eye };
      }
      near(Math.abs(swing), Math.PI, 0.35, id + ' turns round');
      // Right-hand traffic: the rider keeps to the right of the line on the way there and on the way back.
      for (const s of [turn * length - 30, turn * length + 30]) {
        const { d, way } = onRoad(field, s),
          road = center(field, d),
          bike = rideAt(field, s),
          ahead = center(field, d + 2 * way);
        const right = -(ahead.z - road.z) * (bike.x - road.x) + (ahead.x - road.x) * (bike.z - road.z);
        assert.ok(right > 0, id + ' keeps right');
        assert.ok(bike.heading.x * (ahead.x - road.x) + bike.heading.z * (ahead.z - road.z) > 0, id + ' looks ahead');
      }
    }
  }
});

const settings = { kg: 70, ftp: 225, hills: 50 };
const time = Date.UTC(2026, 8, 1, 6);
const open = { id: 'free', title: 'Free ride', steps: [] };
function start(route, at, plan = open, mode = 'terrain') {
  const run = new Session(plan, route, mode, 'trainer', settings);
  run.distance = at;
  run.position = locate(route, at);
  let now = time;
  const ride = (seconds, watts, rpm = watts ? 85 : 0) => {
    for (let i = 0; i < seconds * 5 && run.phase !== 'paused' && !run.done; i++) run.tick(0.2, (now += 200), { watts, rpm });
  };
  ride(1, 150);
  return { run, ride };
}

test('riders brake for the turn at the bottom and climb again', () => {
  const route = load('buchenegg');
  const { run, ride } = start(route, 1.5 * route.length);
  let fastest = 0,
    turning = 99;
  while (run.position.lap === 0) {
    ride(0.2, 150);
    fastest = Math.max(fastest, run.speed);
    if (run.position.left < 1) turning = Math.min(turning, run.speed);
  }
  assert.ok(fastest > 12, 'a real descent: ' + fastest);
  assert.ok(turning <= 4.5, 'a careful turn: ' + turning);
  ride(20, 150);
  assert.ok(run.grade > 3 && run.speed > 1 && run.active);
});

test('rolling down a hill without pedalling is riding, standing still is not', () => {
  const route = load('buchenegg');
  const { run, ride } = start(route, 1.5 * route.length);
  ride(RESTART_GRACE + 10, 150);
  ride(60, 0);
  assert.ok(run.active, 'still rolling after a minute');
  assert.equal(run.samples.at(-1).watts, 0);
  ride(900, 0);
  assert.equal(run.phase, 'paused');
  assert.match(run.endMessage, /Auto-paused/);
  assert.ok(run.position.lap === 1 && run.position.meters < 100, 'it rolled all the way down, over the flat part too');
  // On the way up, in a workout and in ERG the pause comes as before.
  const steps = [{ label: 'Steady', seconds: 3600, from: 150, to: 150 }];
  for (const [at, plan, mode] of [
    [500, open, 'terrain'],
    [1.5 * route.length, { ...open, steps }, 'terrain'],
    [1.5 * route.length, { ...open, steps }, 'erg'],
  ]) {
    const other = start(route, at, plan, mode);
    other.ride(RESTART_GRACE + 10, 150);
    other.ride(7, 0);
    assert.equal(other.run.phase, 'paused', mode + ' at ' + at);
  }
});
