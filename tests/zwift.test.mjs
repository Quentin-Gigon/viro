import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ControlPoint, Trainer } from '../studio/bluetooth.mjs';
import {
  RATIOS,
  START_GEAR,
  ZWIFT,
  ZwiftHub,
  gearBytes,
  inclineBytes,
  rejected,
  varint,
  zigzag,
} from '../studio/zwift.mjs';
import { Session, pressure, ERG_FLOOR } from '../studio/session.mjs';
import { course } from '../studio/routes.mjs';

const data = (...b) => new DataView(Uint8Array.from(b).buffer);
const hex = (bytes) => [...bytes].map((b) => b.toString(16).padStart(2, '0')).join(' ');
const city = course(JSON.parse(readFileSync(new URL('../studio/routes/zurich.json', import.meta.url))));
const settings = { kg: 70, ftp: 225, hills: 50 };
const open = { id: 'open', title: 'Open', steps: [{ label: 'ride', seconds: 600, from: 150, to: 150 }] };

test('Zwift messages match the published captures', () => {
  assert.deepEqual(varint(24000), [0xc0, 0xbb, 0x01]);
  assert.equal(zigzag(-150), 299);
  assert.equal(hex(gearBytes(2.4, 85, 8.31)), '04 2a 0a 10 c0 bb 01 20 bf 06 28 b4 42');
  assert.equal(hex(inclineBytes(0)), '04 22 0a 08 00 10 00 18 ec 27 20 90 03');
  assert.equal(hex(inclineBytes(1.5)).slice(0, 23), '04 22 0b 08 00 10 ac 02');
  assert.equal(new Uint8Array(inclineBytes(30))[6], zigzag(800) & 0x7f | 0x80);
  assert.throws(() => gearBytes(NaN));
  assert.throws(() => inclineBytes(undefined));
  assert.equal(RATIOS.length, 24);
  assert.equal(RATIOS[START_GEAR - 1], 2.4);
  assert.ok(RATIOS.every((r, i) => !i || r > RATIOS[i - 1]));
  assert.ok(rejected(data(0x3e, 8, 4, 16, 5)));
  assert.ok(!rejected(data(0x3e, 8, 4, 16, 0)));
  assert.ok(!rejected(data(0x3e, 8, 0, 16, 5)));
  assert.ok(!rejected(data(0x03, 8, 4, 16, 5)));
});

class Char extends EventTarget {
  constructor(id, svc) {
    super();
    this.id = id;
    this.svc = svc;
    this.writes = [];
  }
  emit(bytes) {
    if (!this.on) return;
    this.value = data(...bytes);
    this.dispatchEvent(new Event('characteristicvaluechanged'));
  }
  async startNotifications() {
    this.on = true;
  }
  async writeValueWithoutResponse(bytes) {
    if (this.svc.broken) throw new Error('GATT write failed');
    this.writes.push([...bytes]);
    if (bytes[0] === 82 && this.svc.answer)
      setTimeout(() => this.svc.chars[ZWIFT.reply].emit([82, 105, 100, 101, 79, 110, 2, 0]), 2);
  }
}
function zwiftServer({ answer = true, present = true } = {}) {
  const svc = { answer, chars: {} };
  for (const id of [ZWIFT.async, ZWIFT.sync, ZWIFT.reply]) svc.chars[id] = new Char(id, svc);
  svc.getCharacteristic = async (id) => svc.chars[id];
  return {
    svc,
    sync: svc.chars[ZWIFT.sync],
    getPrimaryService: async (id) => {
      if (!present || id !== ZWIFT.service) throw new Error('No service');
      return svc;
    },
  };
}
class Point extends EventTarget {
  writes = [];
  async writeValueWithResponse(bytes) {
    this.writes.push([...bytes]);
    setTimeout(() => {
      this.value = data(128, bytes[0], 1);
      this.dispatchEvent(new Event('characteristicvaluechanged'));
    }, 1);
  }
}

test('greeting: answered, silent or missing service', async () => {
  const ok = zwiftServer();
  const hub = await ZwiftHub.open(ok, []);
  assert.ok(hub.ready);
  assert.deepEqual(ok.sync.writes, [[82, 105, 100, 101, 79, 110, 2, 1], [0x41, 8, 5]]);
  await assert.rejects(ZwiftHub.open(zwiftServer({ answer: false }), [], 60), /did not answer/);
  assert.equal(await ZwiftHub.open(zwiftServer({ present: false }), []), null);
});

async function rig(hubOptions) {
  const server = zwiftServer(hubOptions),
    trainer = new Trainer(),
    ch = new Point();
  trainer.dev = { gatt: { connected: true } };
  trainer.ready = true;
  trainer.point = new ControlPoint(ch, 200);
  trainer.hub = await ZwiftHub.open(server, []);
  trainer.hub.onFail = (why) => (trainer.gearIssue = why);
  server.sync.writes.length = 0;
  return { server, trainer, ch, z: server.sync.writes };
}

test('virtual gears: slope then gear on the Zwift service, no FTMS slope, instant shifts', async () => {
  const { trainer, ch, z } = await rig();
  assert.ok(trainer.virtualGears);
  await trainer.begin('terrain');
  assert.deepEqual(ch.writes.map((b) => b[0]), [0, 7]);
  assert.equal(hex(z[0]).slice(0, 5), '04 22');
  assert.equal(hex(z[1]).slice(0, 5), '04 2a');
  await trainer.adjust({ pct: 3, ratio: RATIOS[11], kg: 70 });
  const gear = z.filter((b) => b[1] === 0x2a).at(-1);
  assert.equal(hex(gear).slice(0, 20), '04 2a 0a 10 c0 bb 01');
  await trainer.adjust({ pct: 3, ratio: RATIOS[12], kg: 70 }); // a shift right after is not held back
  assert.deepEqual(z.filter((b) => b[1] === 0x2a).at(-1).slice(3, 7), [0x10, ...varint(26100)]);
  assert.ok(z.some((b) => hex(b) === '00 08 88 04'));
  assert.deepEqual(ch.writes.map((b) => b[0]), [0, 7]);
  // Pausing releases over FTMS first, then levels the road and picks the easiest gear.
  z.length = 0;
  assert.equal(await trainer.easy(), true);
  assert.deepEqual(ch.writes.slice(-2).map((b) => b[0]), [17, 8]);
  assert.equal(hex(z[0]), hex(inclineBytes(0)));
  assert.equal(hex(z[1]), hex(gearBytes(RATIOS[0])));
});

test('ERG stays on FTMS even when the trainer has virtual gears', async () => {
  const { trainer, ch, z } = await rig();
  await trainer.begin('erg');
  await trainer.adjust({ pct: 5, watts: 180, cap: 300, ratio: RATIOS[20] }, true);
  assert.deepEqual(ch.writes, [[0], [7], [5, 180, 0]]);
  assert.equal(z.length, 0);
});

test('a failing or rejecting Zwift service falls back to FTMS slope', async () => {
  const { server, trainer, ch } = await rig();
  await trainer.begin('guided');
  server.svc.broken = true;
  await trainer.adjust({ pct: 0, ratio: RATIOS[14] });
  assert.equal(trainer.virtualGears, false);
  assert.match(trainer.gearIssue, /GATT write failed/);
  await trainer.adjust({ pct: 1.5 }, true);
  assert.deepEqual(ch.writes.at(-1), [17, 0, 0, 150, 0, 32, 11]);
  const second = await rig();
  second.server.svc.chars[ZWIFT.reply].emit([0x3e, 8, 4, 16, 5]);
  assert.equal(second.trainer.virtualGears, false);
  assert.match(second.trainer.gearIssue, /rejected/);
});

test('the setting forces simulated gears, and power-only trainers never use the Zwift service', async () => {
  const { trainer, ch, z } = await rig();
  trainer.simulatedGears = true;
  assert.equal(trainer.virtualGears, false);
  assert.equal(trainer.gearing, 'simulated gears (setting)');
  await trainer.begin('guided');
  await trainer.adjust({ pct: 1, ratio: RATIOS[3] }, true);
  assert.equal(ch.writes.at(-1)[0], 17);
  assert.equal(z.length, 0);
  const powerOnly = await rig();
  powerOnly.trainer.point = null;
  assert.equal(powerOnly.trainer.virtualGears, false);
});

test('session: 24 virtual gears, road-only slope, ERG keeps simulated gears, coach-limited rides get virtual gears', () => {
  const r = new Session(open, city, 'terrain', 'trainer', settings);
  assert.equal(r.topGear, 18);
  r.shift(2);
  assert.equal(r.gear, 8);
  assert.ok(r.setVirtual(true));
  assert.equal(r.gear, START_GEAR + 4);
  assert.equal(r.ratio, RATIOS[START_GEAR + 3]);
  for (let i = 0; i < 30; i++) r.shift(1);
  assert.equal(r.gear, 24);
  assert.equal(r.pct, pressure('terrain', 6, r.grade, 50)); // gears no longer move the slope
  r.arm();
  assert.equal(r.gear, START_GEAR);
  assert.ok(r.setVirtual(false));
  assert.equal(r.gear, 6);
  assert.equal(r.ratio, null);
  const limited = new Session({ ...open, limited: true }, city, 'guided', 'trainer', settings);
  assert.equal(limited.topGear, 18);
  assert.equal(limited.setVirtual(true), true);
  assert.equal(limited.topGear, 24);
  const erg = new Session(open, city, 'erg', 'trainer', settings);
  assert.equal(erg.setVirtual(true), false);
});

// The rider's ERG switch, for the rest of one ride.
const ride = (session, watts, seconds = 6) => {
  for (let i = 0; i < seconds * 2; i++) session.tick(0.5, Date.UTC(2026, 11, 19, 8) + i * 500, { watts, rpm: 90, hr: null });
};
const free = { id: 'free', title: 'Free', steps: [] };

test('ERG switch in a free ride: starts from recent power, shifts by 5 W, back to gears from a light gear', () => {
  const r = new Session(free, city, 'terrain', 'trainer', settings);
  assert.ok(r.setVirtual(true));
  r.shift(6);
  ride(r, 143);
  assert.equal(r.target, null);
  assert.ok(r.canErg);
  assert.ok(r.setErg(true));
  assert.equal(r.isErg, true);
  assert.equal(r.control, 'erg');
  assert.equal(r.virtual, false, 'ERG never rides on virtual gears');
  assert.equal(r.target, 145);
  assert.ok(r.freeErg);
  r.shift(1);
  assert.equal(r.target, 150);
  r.shift(-3);
  assert.equal(r.target, 135);
  assert.equal(r.bias, 0);
  ride(r, 135, 2);
  assert.equal(r.samples.at(-1).target, 135);
  assert.ok(r.active, 'ERG auto-pause rules do not trip while pedalling');
  assert.equal(r.setErg(true), false);
  assert.ok(r.setErg(false));
  assert.equal(r.control, 'terrain');
  assert.equal(r.target, null);
  assert.ok(r.gear <= 6);
  const g = r.gear;
  r.shift(1);
  assert.equal(r.gear, g + 1);
  assert.equal(r.record().mode, 'terrain', 'the saved ride keeps the mode it started in');
  // Near zero power never becomes a near zero target.
  const slow = new Session(free, city, 'guided', 'trainer', settings);
  ride(slow, 20);
  slow.setErg(true);
  assert.equal(slow.target, ERG_FLOOR);
});

test('ERG switch in a workout: step targets with bias when on, guidance when off; coach-limited rides can switch, sensor rides cannot', () => {
  const w = new Session(open, city, 'guided', 'trainer', settings);
  ride(w, 120);
  w.setErg(true);
  assert.equal(w.target, 150);
  assert.equal(w.freeErg, false);
  w.shift(1);
  assert.equal(w.target, 155);
  w.setErg(false);
  assert.equal(w.target, 155, 'the workout target stays on screen');
  assert.equal(w.control, 'guided');
  w.shift(1);
  assert.equal(w.target, 155);
  // An ERG workout switched off rides a flat road with gears.
  const e = new Session(open, city, 'erg', 'trainer', settings);
  assert.ok(e.setErg(false));
  assert.equal(e.control, 'guided');
  assert.equal(e.pct, pressure('erg', e.gear, e.grade, 50));
  e.shift(2);
  assert.equal(e.pct, 1);
  const limited = new Session({ ...open, limited: true }, city, 'guided', 'trainer', settings);
  assert.equal(limited.canErg, true);
  ride(limited, 120);
  assert.equal(limited.setErg(true), true);
  assert.equal(limited.control, 'erg');
  const sensors = new Session(open, city, 'observe', 'trainer', settings);
  assert.equal(sensors.setErg(true), false);
  const back = new Session(open, city, 'erg', 'trainer', settings);
  back.mode = 'observe';
  assert.equal(back.isErg, false, 'switching to sensors only ends ERG');
});

test('ERG handover with virtual gears: release, reset the Zwift gear, take FTMS power; and back to an easy gear', async () => {
  const { trainer, ch, z } = await rig();
  await trainer.begin('terrain');
  await trainer.adjust({ pct: 2, ratio: RATIOS[18], kg: 70 }, true);
  ch.writes.length = 0;
  z.length = 0;
  // Switch on: what RideView.toggleErg does, then the next tick.
  assert.equal(await trainer.easy(), true);
  assert.equal(hex(z[0]), hex(inclineBytes(0)));
  assert.equal(hex(z[1]), hex(gearBytes(RATIOS[0])));
  await trainer.begin('erg');
  await trainer.adjust({ watts: 145, cap: 800, ratio: null }, true);
  assert.deepEqual(ch.writes.map((b) => b[0]), [17, 8, 7, 5]);
  assert.deepEqual(ch.writes.at(-1), [5, 145, 0]);
  assert.equal(z.slice(2).filter((b) => b[0] === 4).length, 0, 'no Zwift slope or gear while in ERG');
  // Switch off: release ERG, then gears start level on the easiest gear.
  ch.writes.length = 0;
  z.length = 0;
  assert.equal(await trainer.easy(), true);
  await trainer.begin('terrain');
  assert.deepEqual(ch.writes.map((b) => b[0]), [17, 8, 7]);
  assert.equal(hex(z.filter((b) => b[1] === 0x2a).at(-1)), hex(gearBytes(RATIOS[0])));
  assert.equal(trainer.mode, 'terrain');
});
