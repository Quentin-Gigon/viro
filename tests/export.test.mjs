import test from 'node:test';
import assert from 'node:assert/strict';
import { buildFit, buildTcx, coursePositions, rideName, rideDescription } from '../studio/export.mjs';

const startedAt = Date.parse('2025-04-05T06:07:08.125Z');
const fitStart = Math.floor(startedAt / 1000) - 631065600;
const point = (t, wall = t, values = {}) => ({
  t, at: startedAt + wall * 1000, distance: 10 * t, speed: 10, altitude: 1.2,
  watts: null, hr: null, rpm: null, target: 987, ...values,
});
const ride = {
  id: 'local-only-id', title: 'R&D <Zürich> 🚲\u0000\ud800', startedAt,
  endedAt: startedAt + 45250, elapsed: 15.25, distance: 150.75, ascent: 3.6,
  samples: [
    point(0, 0, { watts: 0, rpm: 0, speed: 0, altitude: -2.4 }),
    point(5, 5, { watts: 200, rpm: 80, hr: 135, distance: 39.5, speed: 10.222, altitude: -1.2 }),
    point(10, 40, { hr: 145, distance: 99.25, speed: 11.444 }),
    point(15.25, 45.25, { watts: 130, rpm: 70, distance: 150.75, speed: 9.5 }),
  ],
};

// Read raw fields using the wire definitions, independent of the exporter's profile.
function* messages(bytes) {
  const data = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const defs = new Map();
  let p = data[0];
  const end = p + data.readUInt32LE(4);
  assert.equal(end + 2, data.length);
  while (p < end) {
    const header = data[p++], local = header & 15;
    if (header & 64) {
      assert.equal(data[p + 1], 0); // little endian
      const id = data.readUInt16LE(p + 2), n = data[p + 4];
      p += 5;
      const fields = [];
      for (let j = 0; j < n; j++, p += 3) fields.push([data[p], data[p + 1], data[p + 2]]);
      defs.set(local, { id, fields });
    } else {
      const { id, fields } = defs.get(local), values = {};
      for (const [num, width, type] of fields) {
        values[num] = type === 7 ? data.toString('utf8', p, p + width - 1)
          : type === 0x85 ? data.readInt32LE(p) : data.readUIntLE(p, width);
        p += width;
      }
      yield { id, values };
    }
  }
  assert.equal(p, end);
}
const select = (list, id) => list.filter(m => m.id === id).map(m => m.values);

function crc(data) {
  const table = [0, 0xcc01, 0xd801, 0x1400, 0xf001, 0x3c00, 0x2800, 0xe401,
    0xa001, 0x6c00, 0x7800, 0xb401, 0x5000, 0x9c01, 0x8801, 0x4400];
  let value = 0;
  for (const byte of data) {
    value = (value >>> 4) ^ table[(value ^ byte) & 15];
    value = (value >>> 4) ^ table[(value ^ (byte >>> 4)) & 15];
  }
  return value;
}

test('FIT checksums, activity metadata, chronology, sensor units and privacy', () => {
  const bytes = buildFit(ride);
  assert.ok(bytes instanceof Uint8Array);
  assert.equal(bytes[0], 14);
  assert.equal(Buffer.from(bytes).toString('ascii', 8, 12), '.FIT');
  assert.equal(crc(bytes.subarray(0, 14)), 0);
  assert.equal(crc(bytes), 0);
  const list = [...messages(bytes)];
  assert.deepEqual(list.map(m => m.id), [0, 49, 23, 12, 21, 20, 20, 21, 21, 20, 20, 21, 19, 18, 34]);
  assert.deepEqual(list[0].values, { 0: 4, 1: 255, 2: 0, 4: fitStart, 8: 'Viro' });
  assert.deepEqual(list[2].values, { 0: 0, 2: 255, 4: 0, 27: 'Viro', 253: fitStart });
  assert.deepEqual(list[3].values, { 0: 2, 1: 58 }); // cycling, virtual activity
  assert.deepEqual(select(list, 21).map(e => [e[253] - fitStart, e[0], e[1]]),
    [[0, 0, 0], [5, 0, 4], [35, 0, 0], [45, 0, 4]]);
  const records = select(list, 20);
  assert.deepEqual(records.map(r => r[253] - fitStart), [0, 5, 40, 45]);
  assert.deepEqual(records[0], { 253: fitStart, 2: 2488, 3: 255, 4: 0, 5: 0, 6: 0, 7: 0 });
  assert.deepEqual(records[2], { 253: fitStart + 40, 2: 2506, 3: 145, 4: 255, 5: 9925, 6: 11444, 7: 65535 });
  assert.ok(!Buffer.from(bytes).includes(ride.id));
});

test('FIT lap and session distinguish wall time from active time and include measured zeros', () => {
  const list = [...messages(buildFit(ride))];
  const [lap] = select(list, 19), [session] = select(list, 18), [activity] = select(list, 34);
  for (const [m, first] of [[lap, 13], [session, 14]]) {
    assert.deepEqual([m[2], m[253], m[7], m[8], m[9]], [fitStart, fitStart + 45, 45250, 15250, 15075]);
    assert.deepEqual(Array.from({ length: 9 }, (_, i) => m[first + i]),
      [9885, 11444, 140, 145, 50, 80, 110, 200, 4]);
  }
  assert.deepEqual([lap[24], lap[25], lap[39]], [7, 2, 58]);
  assert.deepEqual([session[5], session[6], session[25], session[26]], [2, 58, 0, 1]);
  assert.equal(session[3], undefined); // no course, no position
  assert.deepEqual([activity[0], activity[1], activity[253]], [15250, 1, fitStart + 45]);
});

test('TCX uses real timestamps, separate tracks, biking cadence, Garmin extensions and safe XML', () => {
  const xml = buildTcx(ride);
  assert.ok(xml.includes('<Activity Sport="Biking"><Id>2025-04-05T06:07:08.125Z</Id>'));
  assert.ok(xml.includes('<TotalTimeSeconds>15.25</TotalTimeSeconds><DistanceMeters>150.75</DistanceMeters>'));
  assert.ok(xml.includes('<AverageHeartRateBpm><Value>140</Value></AverageHeartRateBpm>'));
  assert.ok(xml.includes('<Cadence>50</Cadence><TriggerMethod>Manual</TriggerMethod>'));
  assert.ok(xml.includes('<Notes>Viro: R&amp;D &lt;Zürich&gt; 🚲</Notes>'));
  assert.ok(buildTcx({ ...ride, courseName: 'Zürich Lakefront', title: 'Endurance' }).includes('<Notes>Viro: Zürich Lakefront · Endurance</Notes>'));
  assert.ok(xml.includes('<ns3:AvgSpeed>9.885</ns3:AvgSpeed><ns3:MaxBikeCadence>80</ns3:MaxBikeCadence>'));
  assert.ok(xml.includes('<ns3:AvgWatts>110</ns3:AvgWatts><ns3:MaxWatts>200</ns3:MaxWatts>'));
  assert.equal(xml.match(/<Track>/g).length, 2);
  const points = Array.from(xml.matchAll(/<Trackpoint>(.*?)<\/Trackpoint>/g), m => m[1]);
  assert.equal(points.length, 4);
  assert.ok(points[0].includes('<AltitudeMeters>-2.4</AltitudeMeters>'));
  assert.ok(points[0].includes('<ns3:Speed>0</ns3:Speed><ns3:Watts>0</ns3:Watts>'));
  assert.ok(points[2].includes('<Time>2025-04-05T06:07:48.125Z</Time>'));
  assert.ok(points[2].includes('<HeartRateBpm><Value>145</Value></HeartRateBpm>'));
  assert.doesNotMatch(points[2], /Cadence|Watts/);
  assert.doesNotMatch(xml, /Position|Device|UnitId|local-only-id|987|null|undefined|NaN/);
});

test('single sample without sensors omits measurements and never substitutes the target', () => {
  const single = { ...ride, endedAt: startedAt, distance: 0, elapsed: 0, ascent: 0,
    samples: [point(0, 0, { speed: 0, hr: 0, altitude: null })] };
  const list = [...messages(buildFit(single))];
  const [record] = select(list, 20), [session] = select(list, 18);
  assert.deepEqual([record[2], record[3], record[4], record[7]], [65535, 255, 255, 65535]);
  assert.deepEqual([session[16], session[18], session[20]], [255, 255, 65535]);
  const xml = buildTcx(single);
  assert.equal(xml.match(/<Trackpoint>/g).length, 1);
  assert.doesNotMatch(xml, /HeartRate|Cadence|Watts|Altitude|NaN|Infinity/);
  assert.ok(xml.includes('<Calories>0</Calories>'));
});

test('idle time before the first sample, multiple pauses and saving while paused', () => {
  const paused = { ...ride, elapsed: 60, distance: 600, endedAt: startedAt + 95000,
    samples: [point(0, 5), point(20, 25), point(40, 55), point(60, 85)] };
  const list = [...messages(buildFit(paused))];
  assert.deepEqual(select(list, 21).map(e => e[253] - fitStart), [5, 25, 35, 55, 65, 85]);
  assert.equal(select(list, 34)[0][253] - fitStart, 95);
  assert.equal(buildTcx(paused).match(/<Track>/g).length, 3);
});

test('a late final reading remains inside the session without a spurious pause', () => {
  const late = { ...ride, elapsed: 10, distance: 100, endedAt: startedAt + 9900,
    samples: [point(0), point(10)] };
  const list = [...messages(buildFit(late))];
  const [session] = select(list, 18);
  assert.deepEqual([session[253], session[7], session[8]], [fitStart + 10, 10000, 10000]);
  assert.equal(select(list, 21).length, 2);
  assert.equal(buildTcx(late).match(/<Track>/g).length, 1);
});

test('half-RPM readings are averaged before rounding', () => {
  const fractional = { ...ride, elapsed: 1, distance: 10, endedAt: startedAt + 1000,
    samples: [point(0, 0, { rpm: 80.5 }), point(1, 1, { rpm: 81.5 })] };
  const [session] = select([...messages(buildFit(fractional))], 18);
  assert.deepEqual([session[18], session[19]], [81, 82]);
  assert.ok(buildTcx(fractional).includes('<Cadence>81</Cadence><TriggerMethod>Manual</TriggerMethod>'));
});

test('a dense long ride preserves 32-bit times and distances without argument or stack limits', () => {
  const elapsed = 131072;
  const long = { ...ride, elapsed, distance: elapsed * 10, endedAt: startedAt + elapsed * 1000,
    samples: Array.from({ length: elapsed + 1 }, (_, i) => point(i)) };
  let count = 0, timers = 0, session;
  for (const m of messages(buildFit(long))) {
    if (m.id === 20) count++;
    if (m.id === 21) timers++;
    if (m.id === 18) session = m.values;
  }
  assert.equal(count, elapsed + 1);
  assert.equal(timers, 2);
  assert.deepEqual([session[7], session[8], session[9]], [131072000, 131072000, 131072000]);
  const sparse = { ...long, samples: [point(0), point(elapsed)] };
  const xml = buildTcx(sparse);
  assert.equal(xml.match(/<Track>/g).length, 1);
  assert.ok(xml.includes('<TotalTimeSeconds>131072</TotalTimeSeconds>'));
});

test('malformed rides and unrepresentable FIT ranges fail instead of wrapping fields', () => {
  for (const build of [buildFit, buildTcx]) {
    assert.throws(() => build({ ...ride, samples: [] }), RangeError);
    assert.throws(() => build({ ...ride, samples: [point(8), point(7)] }), RangeError);
    assert.throws(() => build({ ...ride, distance: NaN }), RangeError);
  }
  assert.throws(() => buildFit({ ...ride, distance: 42949673 }), RangeError);
  assert.throws(() => buildFit({ ...ride, endedAt: startedAt + 4294967295 }), RangeError);
});

test('a surveyed course places each sample by virtual distance, lap after lap', () => {
  // 50 m east along 47.3667 N near Bürkliplatz and back; the ride covers one and a half laps.
  const course = { points: [[0, 408, 47.3667, 8.54], [50, 409, 47.3667, 8.5406], [100, 408, 47.3667, 8.54]] };
  const at = coursePositions(ride, course);
  assert.equal(at.length, 4);
  assert.deepEqual(at.map(([lat, lon]) => [lat, +lon.toFixed(6)]),
    [[47.3667, 8.54], [47.3667, 8.540474], [47.3667, 8.540009], [47.3667, 8.540591]]);
  const list = [...messages(buildFit(ride, { course }))];
  const records = select(list, 20), [lap] = select(list, 19), [session] = select(list, 18);
  const deg = v => +(v * 180 / 2 ** 31).toFixed(6);
  assert.deepEqual(records.map(r => [deg(r[0]), deg(r[1])]),
    at.map(([lat, lon]) => [+lat.toFixed(6), +lon.toFixed(6)]));
  assert.deepEqual([deg(session[3]), deg(session[4])], [47.3667, 8.54]);
  assert.deepEqual([deg(lap[5]), deg(lap[6])], [47.3667, 8.540591]);
  const xml = buildTcx(ride, { course });
  assert.ok(xml.includes('<Time>2025-04-05T06:07:08.125Z</Time><Position><LatitudeDegrees>47.3667000</LatitudeDegrees><LongitudeDegrees>8.5400000</LongitudeDegrees></Position><AltitudeMeters>'));
  assert.equal(xml.match(/<Position>/g).length, 4);
  assert.equal(coursePositions(ride, { points: [[0, 0, 0, 0]] }), null);
  assert.equal(coursePositions(ride, null), null);
});

test('ride names and descriptions say Viro and the course', () => {
  const r = { ...ride, courseName: 'Zürich Lakefront', title: 'Endurance 45' };
  assert.equal(rideName(r), 'Viro: Zürich Lakefront');
  assert.equal(rideDescription(r), 'Ridden indoors on Viro · Endurance 45.');
  assert.equal(rideName({ samples: [] }), 'Viro: Indoor ride');
  assert.doesNotMatch(rideName(r) + rideDescription(r), /Golden Hour/);
});
