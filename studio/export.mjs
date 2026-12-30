// Offline exports of one indoor cycling session. Only measured fields are copied.
// Absolute times are Unix milliseconds. The ride and sample timers exclude pauses.
// Positions come only from a public surveyed course passed by the caller: each
// sample's virtual distance is placed on that course, lap by lap or there and back.
import { place } from './routes.mjs';

const APP = 'Viro';
const U16_MAX = 0xfffe, U32_MAX = 0xfffffffe; // all ones means unavailable in FIT

function integer(value, max, min = 0) {
  if (!Number.isFinite(value) || value < min) return null;
  const n = Math.round(value);
  return n <= max ? n : null;
}

const heartRate = value => integer(value, 254, 1);
const cadence = value => integer(value, 254);
const power = value => integer(value, U16_MAX);
const speed = value => Number.isFinite(value) && value >= 0 ? value : null;

/** WGS84 [lat, lon] for each sample on a course of [metres, altitude, lat, lon] points, or null. */
export function coursePositions(ride, course) {
  const points = course?.points;
  if (!Array.isArray(points) || points.length < 2) return null;
  const length = points[points.length - 1][0];
  if (!(length > 0) || !points.every(p => Number.isFinite(p[0]) && Math.abs(p[2]) <= 90 && Math.abs(p[3]) <= 180)) return null;
  return ride.samples.map(({ distance }) => {
    const m = place({ length, oneWay: course.oneWay }, distance).meters;
    let a = 0, b = points.length - 1;
    while (b > a + 1) {
      const mid = (a + b) >> 1;
      if (points[mid][0] <= m) a = mid;
      else b = mid;
    }
    const t = Math.min(1, Math.max(0, (m - points[a][0]) / (points[b][0] - points[a][0] || 1)));
    return [points[a][2] + (points[b][2] - points[a][2]) * t, points[a][3] + (points[b][3] - points[a][3]) * t];
  });
}

/** Whether buildFit and buildTcx put positions in the file for this ride and course. Strava hides the map of a trainer-flagged ride, so Send to Strava asks this and nothing else. */
export const hasPositions = (ride, course) => coursePositions(ride, course) != null;

/** The name and description an uploaded or downloaded ride carries, e.g. "Viro: Zürich Lakefront". */
export function rideName(ride) {
  return APP + ': ' + (ride.courseName || ride.title || 'Indoor ride');
}
export function rideDescription(ride) {
  return 'Ridden indoors on ' + APP + (ride.title ? ' · ' + ride.title : '') + '.';
}

function metric(encode) {
  let sum = 0, count = 0, max = null;
  return {
    add(value) {
      const encoded = encode(value);
      if (encoded == null) return;
      // Average the original readings before rounding, e.g. half-RPM cadence.
      sum += value;
      count++;
      if (max == null || encoded > max) max = encoded;
    },
    get average() { return count ? Math.round(sum / count) : null; },
    get max() { return max; },
  };
}

function summarize(ride) {
  const { startedAt, endedAt, elapsed, distance, samples } = ride;
  if (!Array.isArray(samples) || !samples.length) throw new RangeError('No ride samples to export');
  // The recorder and save action can straddle a clock tick. Retain the last
  // real sample and keep timer time within the recorded wall-clock interval.
  const endTime = Math.max(endedAt, samples[samples.length - 1].at);
  const wall = Math.round(endTime - startedAt);
  const timer = Math.round(elapsed * 1000);
  if (![startedAt, endedAt, elapsed, distance].every(Number.isFinite) ||
      elapsed < 0 || distance < 0 || endedAt < startedAt ||
      endTime > endedAt + 1000 || timer > wall + 3000) {
    throw new RangeError('Invalid ride times or distance');
  }
  const active = Math.min(timer, wall);

  const hr = metric(heartRate), rpm = metric(cadence), watts = metric(power), velocity = metric(speed);
  const pauses = new Map();
  let timerStart = startedAt, previousAt = startedAt, previousT = 0, paused = 0;
  for (const [i, s] of samples.entries()) {
    if (!Number.isFinite(s.at) || s.at < previousAt || s.at > endTime ||
        !Number.isFinite(s.t) || s.t < previousT || !Number.isFinite(s.distance) || s.distance < 0) {
      throw new RangeError(`Invalid ride sample at index ${i}`);
    }
    // A sparse recording is not a pause. Only a divergence between the two
    // clocks indicates one. Bound it by the ride's actual total stopped time.
    const stopped = Math.min(wall - active, s.at - startedAt - Math.round(s.t * 1000));
    const gap = Math.min(stopped - paused, s.at - previousAt);
    if (gap >= 1000) {
      // The exact stop is unknown between samples. Put it after the last point.
      if (i === 0) timerStart += gap;
      else pauses.set(i, { stop: previousAt, resume: previousAt + gap });
      paused += gap;
    }
    previousAt = s.at;
    previousT = s.t;
    hr.add(s.hr);
    rpm.add(s.rpm);
    watts.add(s.watts);
    velocity.add(s.speed);
  }
  // A ride saved while paused has no subsequent restart or trackpoint.
  const tail = wall - active - paused;
  const timerStop = tail >= 1000 ? Math.max(previousAt, endTime - tail) : endTime;
  return {
    wall, active, timerStart, timerStop, endTime, pauses, hr, rpm, watts,
    avgSpeed: active ? distance * 1000 / active : null,
    maxSpeed: velocity.max,
    ascent: Number.isFinite(ride.ascent) && ride.ascent >= 0 ? Math.round(ride.ascent) : null,
  };
}

// FIT protocol 2.0, profile 21.223. Field types are [size, base type].
const ENUM = [1, 0], U8 = [1, 2], U16 = [2, 0x84], S32 = [4, 0x85], U32 = [4, 0x86];
const semicircles = degrees => Math.round(degrees * 2 ** 31 / 180);
const SPORT = 2, SUB_SPORT = 58; // cycling, virtual_activity: Strava files this as a Virtual Ride
const appName = new TextEncoder().encode(APP + '\0');
const NAME = [appName.length, 7];
const FIT_EPOCH = Date.UTC(1989, 11, 31);
const fitTime = at => Math.floor((at - FIT_EPOCH) / 1000);

function crc16(bytes, length) {
  let crc = 0;
  for (let i = 0; i < length; i++) {
    crc ^= bytes[i];
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xa001 : 0);
  }
  return crc;
}

// Each schema is defined just before its first message. Field tuples contain
// [profile field number, type, optional fixed value]. Missing readings use the
// FIT invalid value for the field width, never zero. Size once for long rides.
function fitWriter(schemas) {
  let size = 14 + 2;
  for (const { fields, count = 1 } of schemas) {
    const width = fields.reduce((n, [, [bytes]]) => n + bytes, 1);
    size += 6 + fields.length * 3 + width * count;
  }
  const bytes = new Uint8Array(size);
  const view = new DataView(bytes.buffer);
  let pos = 14, nextLocal = 0;
  function write(schema, ...values) {
    const { id, fields } = schema;
    if (schema.local == null) {
      schema.local = nextLocal++;
      bytes.set([0x40 | schema.local, 0, 0, id & 255, id >>> 8, fields.length], pos);
      pos += 6;
      for (const [num, [width, type]] of fields) {
        bytes.set([num, width, type], pos);
        pos += 3;
      }
    }
    bytes[pos++] = schema.local;
    let index = 0;
    for (const [, [width, type], fixed] of fields) {
      const value = fixed === undefined ? values[index++] : fixed;
      if (type === 7) bytes.set(value, pos);
      else if (width === 1) bytes[pos] = value ?? 0xff;
      else if (width === 2) view.setUint16(pos, value ?? 0xffff, true);
      else if (type === 0x85) view.setInt32(pos, value ?? 0x7fffffff, true);
      else view.setUint32(pos, value ?? 0xffffffff, true);
      pos += width;
    }
  }
  function finish() {
    if (pos !== size - 2) throw new Error('FIT message count mismatch');
    bytes.set([14, 0x20]);
    view.setUint16(2, 21223, true);
    view.setUint32(4, pos - 14, true);
    bytes.set([0x2e, 0x46, 0x49, 0x54], 8); // .FIT
    view.setUint16(12, crc16(bytes, 12), true);
    view.setUint16(pos, crc16(bytes, pos), true);
    return bytes;
  }
  return { write, finish };
}

function fitDistance(metres) {
  const cm = integer(metres * 100, U32_MAX);
  if (cm == null) throw new RangeError('Distance exceeds the FIT field range');
  return cm;
}
const fitSpeed = v => v == null ? null : integer(v * 1000, U16_MAX);

/**
 * Encode a single-lap virtual cycling FIT activity, including start, pause, resume
 * and stop events. Pass { course } for a surveyed real-world course to add positions.
 */
export function buildFit(ride, { course } = {}) {
  const stats = summarize(ride);
  const where = coursePositions(ride, course)?.map(([lat, lon]) => [semicircles(lat), semicircles(lon)]);
  const { wall, active, hr, rpm, watts, pauses } = stats;
  const start = fitTime(ride.startedAt), end = fitTime(stats.endTime);
  if (start < 0x10000000 || end > U32_MAX || wall > U32_MAX || active > U32_MAX) {
    throw new RangeError('Time exceeds the FIT field range');
  }

  // Development manufacturer, software creator. No physical device identifiers.
  const fileId = { id: 0, fields: [[0, ENUM, 4], [1, U16, 255], [2, U16, 0], [4, U32, start], [8, NAME, appName]] };
  const creator = { id: 49, fields: [[0, U16, 100]] };
  const device = { id: 23, fields: [[253, U32, start], [0, U8, 0], [2, U16, 255], [4, U16, 0], [27, NAME, appName]] };
  const sport = { id: 12, fields: [[0, ENUM, SPORT], [1, ENUM, SUB_SPORT]] };
  const timer = { id: 21, count: 2 + 2 * pauses.size, fields: [
    [253, U32], [0, ENUM, 0], [1, ENUM], [4, U8, 0],
  ] };
  const record = { id: 20, count: ride.samples.length, fields: [
    [253, U32], [5, U32], [6, U16], [2, U16], [3, U8], [4, U8], [7, U16], ...(where ? [[0, S32], [1, S32]] : []),
  ] };
  const first = where?.[0], last = where?.[where.length - 1];
  const startAt = where ? [[3, S32, first[0]], [4, S32, first[1]]] : [];
  const common = [
    [254, U16, 0], [253, U32, end], [1, ENUM, 1], [2, U32, start],
    [7, U32, wall], [8, U32, active], [9, U32, fitDistance(ride.distance)],
  ];
  // The nine corresponding summary fields start at 13 for laps and 14 for sessions.
  const metrics = first => [
    [first, U16, fitSpeed(stats.avgSpeed)], [first + 1, U16, fitSpeed(stats.maxSpeed)],
    [first + 2, U8, hr.average], [first + 3, U8, hr.max],
    [first + 4, U8, rpm.average], [first + 5, U8, rpm.max],
    [first + 6, U16, watts.average], [first + 7, U16, watts.max],
    [first + 8, U16, integer(stats.ascent, U16_MAX)],
  ];
  const lap = { id: 19, fields: [
    ...common, ...startAt, ...(where ? [[5, S32, last[0]], [6, S32, last[1]]] : []),
    [0, ENUM, 9], ...metrics(13), [23, ENUM, 0], [24, ENUM, 7], [25, ENUM, SPORT], [39, ENUM, SUB_SPORT],
  ] };
  const session = { id: 18, fields: [
    ...common, ...startAt, [0, ENUM, 8], [5, ENUM, SPORT], [6, ENUM, SUB_SPORT], ...metrics(14),
    [25, U16, 0], [26, U16, 1], [28, ENUM, 0],
  ] };
  const activity = { id: 34, fields: [
    [253, U32, end], [0, U32, active], [1, U16, 1], [2, ENUM, 0], [3, ENUM, 26], [4, ENUM, 1],
  ] };
  const { write, finish } = fitWriter([fileId, creator, device, sport, timer, record, lap, session, activity]);
  write(fileId);
  write(creator);
  write(device);
  write(sport);
  write(timer, fitTime(stats.timerStart), 0);
  for (const [i, s] of ride.samples.entries()) {
    const pause = pauses.get(i);
    if (pause) {
      write(timer, fitTime(pause.stop), 4); // stop_all
      write(timer, fitTime(pause.resume), 0);
    }
    const height = Number.isFinite(s.altitude) ? integer((s.altitude + 500) * 5, U16_MAX) : null;
    write(record, fitTime(s.at), fitDistance(s.distance), fitSpeed(speed(s.speed)), height,
      heartRate(s.hr), cadence(s.rpm), power(s.watts), ...(where ? where[i] : []));
  }
  write(timer, fitTime(stats.timerStop), 4);
  write(lap);
  write(session);
  write(activity);
  return finish();
}

const iso = at => new Date(at).toISOString();
const tag = (name, value) => value == null ? '' : `<${name}>${value}</${name}>`;
const bpm = (name, value) => value == null ? '' : tag(name, tag('Value', value));
const decimal = n => n == null ? null : Number(n.toFixed(3));
function xmlText(value) {
  return value.replace(/[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Encode TCX v2 with Garmin ActivityExtension v2 power and speed fields. Positions as in buildFit. */
export function buildTcx(ride, { course } = {}) {
  const { active, hr, rpm, watts, avgSpeed, maxSpeed, ascent, pauses } = summarize(ride);
  const where = coursePositions(ride, course);
  const start = iso(ride.startedAt);
  const blocks = [];
  // TCX requires Calories even if unknown. It has no native ascent summary.
  const lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2" xmlns:ns3="http://www.garmin.com/xmlschemas/ActivityExtension/v2">',
    `<Activities><Activity Sport="Biking"><Id>${start}</Id><Lap StartTime="${start}">`,
    tag('TotalTimeSeconds', active / 1000) + tag('DistanceMeters', decimal(ride.distance)),
    tag('MaximumSpeed', decimal(maxSpeed)) + '<Calories>0</Calories>',
    bpm('AverageHeartRateBpm', hr.average) + bpm('MaximumHeartRateBpm', hr.max),
    '<Intensity>Active</Intensity>' + tag('Cadence', rpm.average) + '<TriggerMethod>Manual</TriggerMethod>',
    '<Track>',
  ];
  for (const [i, s] of ride.samples.entries()) {
    if (pauses.has(i)) lines.push('</Track><Track>');
    const ext = tag('ns3:Speed', decimal(speed(s.speed))) + tag('ns3:Watts', power(s.watts));
    const position = where ? tag('Position', tag('LatitudeDegrees', where[i][0].toFixed(7)) +
      tag('LongitudeDegrees', where[i][1].toFixed(7))) : '';
    lines.push('<Trackpoint>' + tag('Time', iso(s.at)) + position +
      tag('AltitudeMeters', Number.isFinite(s.altitude) ? decimal(s.altitude) : null) +
      tag('DistanceMeters', decimal(s.distance)) + bpm('HeartRateBpm', heartRate(s.hr)) +
      tag('Cadence', cadence(s.rpm)) + (ext ? tag('Extensions', tag('ns3:TPX', ext)) : '') + '</Trackpoint>');
    // Flatten batches so long rides don't retain every small string until save.
    if (lines.length >= 512) {
      blocks.push(lines.join('\n'));
      lines.length = 0;
    }
  }
  const ext = tag('ns3:AvgSpeed', decimal(avgSpeed)) + tag('ns3:MaxBikeCadence', rpm.max) +
    tag('ns3:AvgWatts', watts.average) + tag('ns3:MaxWatts', watts.max);
  lines.push('</Track>');
  if (ascent != null) lines.push(tag('Notes', `${ascent} m of ascent`));
  if (ext) lines.push(tag('Extensions', tag('ns3:LX', ext)));
  lines.push('</Lap>', tag('Notes', xmlText(rideName(ride) + (ride.courseName && ride.title ? ' · ' + ride.title : ''))), '</Activity></Activities></TrainingCenterDatabase>');
  blocks.push(lines.join('\n'));
  return blocks.join('\n');
}
