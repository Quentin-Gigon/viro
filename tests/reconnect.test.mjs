// A trainer, strap or handlebars that drops during a ride. Uses the same simulated devices as the browser test.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const every = globalThis.setInterval;
globalThis.window = globalThis;
globalThis.setInterval = (...a) => every(...a).unref(); // the fixture's clock must not keep the tests running
await import('./fake-bluetooth.js');
globalThis.setInterval = every;
const sim = globalThis.testBike;
const { Trainer, HeartStrap, comeBack, covered, bluetoothError, recall } = await import('../studio/bluetooth.mjs');
const { Bars } = await import('../studio/controls.mjs');

const LEVEL = [17, 0, 0, 0, 0, 32, 11]; // road slope 0%
const fast = [1, 1, 1];
const until = async (check, why) => {
  for (let n = 0; n < 400; n++) {
    if (check()) return;
    await new Promise((r) => setTimeout(r, 5));
  }
  assert.fail(why);
};
async function riding(mode, command, zwift = 'absent') {
  Object.assign(sim, { zwift, decline: null, covered: false, mode: 'normal', drop: false, power: 150, cadence: 88 });
  sim.away.clear();
  const drops = [];
  const trainer = new Trainer(undefined, (why) => drops.push(why));
  await trainer.pair();
  if (mode) {
    await trainer.begin(mode);
    await trainer.adjust(command, true);
  }
  sim.writes.length = sim.zwrites.length = 0;
  return { trainer, drops };
}

test('a trainer that drops under load is eased before it counts as back', async () => {
  const { trainer, drops } = await riding('terrain', { pct: 6 });
  sim.away.add('trainer');
  sim.disconnect();
  assert.equal(drops.length, 1);
  assert.equal(trainer.connected, false);
  assert.deepEqual(trainer.lost.held, { mode: 'terrain', gear: false });
  // Nothing can confirm the release while it is away.
  assert.equal(await trainer.easy(), false);
  const back = trainer.comeBack(() => true, fast);
  await until(() => trainer.lost.tries > 1, 'no attempts were made');
  assert.equal(trainer.lost.why, ''); // out of reach is not news
  assert.deepEqual(sim.writes, []);
  sim.away.clear();
  assert.equal(await back, true);
  // Control, a level road, pause. Nothing that would start or load it.
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  assert.ok(trainer.connected && trainer.control && !trainer.active);
  assert.equal(trainer.lost, null);
  assert.equal(trainer.held, null);
  // The ride then takes it up again as after any pause.
  await trainer.begin('terrain');
  assert.deepEqual(sim.writes.slice(3).map((b) => b[0]), [7, 17]);
  await trainer.disconnect();
});
test('a trainer chosen earlier is reached again without the browser’s device list', async () => {
  const { trainer } = await riding();
  assert.equal(trainer.known, false); // it is connected
  assert.equal(new Trainer().known, false); // never chosen
  sim.disconnect();
  assert.equal(trainer.known, true);
  const asked = sim.requests.length;
  sim.away.add('trainer');
  await assert.rejects(trainer.rejoin(), { name: 'NetworkError' });
  assert.equal(trainer.known, true); // still worth another try
  sim.away.clear();
  await Promise.all([trainer.rejoin(), trainer.rejoin()]);
  assert.ok(trainer.connected && trainer.control);
  assert.equal(sim.requests.length, asked);
  assert.deepEqual(sim.writes, []); // connecting never changes the resistance
  // The rider let it go for another app, and comes back to it.
  await trainer.disconnect();
  assert.equal(trainer.known, true);
  await trainer.rejoin();
  assert.ok(trainer.connected);
  // One that dropped under load is still eased first.
  await trainer.begin('terrain');
  await trainer.adjust({ pct: 5 }, true);
  sim.writes.length = 0;
  sim.disconnect();
  await trainer.rejoin();
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  await trainer.disconnect();
});
test('a trainer that was not under load comes back without a single command', async () => {
  for (const eased of [false, true]) {
    const { trainer } = await riding(eased && 'terrain', { pct: 3 });
    if (eased) assert.equal(await trainer.easy(), true);
    sim.writes.length = 0;
    sim.disconnect();
    assert.equal(trainer.lost.held, null);
    assert.equal(await trainer.comeBack(() => true, fast), true);
    assert.deepEqual(sim.writes, []);
    await trainer.disconnect();
  }
});
test('a virtual gear is let go as well', async () => {
  const { trainer } = await riding('terrain', { pct: 4, ratio: 3.65, kg: 70 }, 'ok');
  sim.disconnect();
  assert.deepEqual(trainer.lost.held, { mode: 'terrain', gear: true });
  assert.equal(await trainer.comeBack(() => true, fast), true);
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  // After the greeting: road level first, then the easiest gear (0.75).
  const sent = sim.zwrites.filter((b) => b[0] === 4);
  assert.deepEqual(sent.map((b) => b[1]), [0x22, 0x2a]);
  assert.deepEqual(sent[1].slice(4, 6), [0xcc, 0x3a]);
  await trainer.disconnect();
});
test('a trainer that will not confirm the release is not handed back, and Viro keeps trying', async () => {
  const { trainer } = await riding('erg', { watts: 210, cap: 800 });
  sim.disconnect();
  sim.decline = [17, 5, 8];
  const back = trainer.comeBack(() => true, fast);
  await until(() => trainer.lost?.why, 'no attempt was made');
  assert.match(trainer.lost.why, /did not confirm that it let go/);
  assert.equal(trainer.connected, false);
  assert.ok(trainer.lost.held);
  // Every attempt asks for the same light load and nothing else.
  assert.ok(sim.writes.every((b) => [0, 17, 8].includes(b[0]) || (b[0] === 5 && b[1] === 50)), sim.writes.join(' | '));
  sim.decline = null;
  assert.equal(await back, true);
  assert.equal(trainer.lost, null);
  await trainer.disconnect();
});
test('a trainer another app has taken over does not count as back', async () => {
  const { trainer } = await riding('terrain', { pct: 2 });
  assert.equal(await trainer.easy(), true);
  sim.disconnect();
  sim.mode = 'passive'; // answers with power only
  const back = trainer.comeBack(() => true, fast);
  await until(() => trainer.lost?.why, 'no attempt was made');
  assert.match(trainer.lost.why, /without resistance control/);
  assert.equal(trainer.connected, false);
  sim.mode = 'normal';
  assert.equal(await back, true);
  await trainer.disconnect();
});
test('while something covers the app Viro waits, and says what is in the way', async () => {
  const { trainer } = await riding('terrain', { pct: 4 });
  sim.covered = true;
  await assert.rejects(trainer.adjust({ pct: 5 }, true), covered);
  assert.equal(await trainer.easy(), false);
  trainer.dev.gatt.disconnect();
  const back = trainer.comeBack(() => true, fast);
  await until(() => trainer.lost.why, 'no attempt was made');
  assert.equal(trainer.lost.why, 'Viro has to be in front to reach the trainer.');
  assert.deepEqual(sim.writes, []);
  sim.covered = false;
  assert.equal(await back, true);
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  await trainer.disconnect();
});
test('the app and the page agree on what a covered app says', () => {
  const said = ['RideController', 'BluetoothHub'].flatMap((name) => {
    const swift = readFileSync(new URL('../ios/Ride/' + name + '.swift', import.meta.url), 'utf8');
    return [...swift.matchAll(/"SecurityError\|([^"]*active[^"]*)"/g)].map((m) => m[1]);
  });
  assert.equal(said.length, 2);
  for (const message of said) assert.ok(covered(new DOMException(message, 'SecurityError')), message);
  // A browser that blocks Bluetooth is something else, and the rider has to change it.
  const blocked = new DOMException('Bluetooth access is blocked for this site.', 'SecurityError');
  assert.equal(covered(blocked), false);
  assert.match(bluetoothError(blocked), /Allow Bluetooth/);
});
test('asking stops when the ride ends, and a late answer is not held on to', async () => {
  const { trainer, drops } = await riding('terrain', { pct: 5 });
  sim.away.add('trainer');
  sim.disconnect();
  const back = trainer.comeBack(() => true, fast);
  await until(() => trainer.lost.tries, 'no attempt was made');
  trainer.stopAsking();
  sim.away.clear();
  assert.equal(await back, false);
  assert.equal(trainer.connected, false);
  assert.equal(trainer.dev, null);
  // It may still be holding the climb, so the next pairing lets go first.
  assert.ok(trainer.lost.held);
  assert.deepEqual(sim.writes, []);
  await trainer.pair();
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  assert.equal(drops.length, 1);
  await trainer.disconnect();
});
test('asking gets rarer, and stops once nobody wants the device', async () => {
  let tries = 0,
    wanted = true;
  const failed = [];
  const back = await comeBack(
    async () => {
      if (++tries === 3) wanted = false;
      throw new Error('try ' + tries);
    },
    () => wanted,
    (e) => failed.push(e.message),
    fast,
  );
  assert.equal(back, false);
  assert.deepEqual(failed, ['try 1', 'try 2', 'try 3']);
});
test('a strap or handlebars that drops during a ride comes back by itself', async () => {
  for (const name of ['strap', 'bars']) {
    const said = [];
    const device =
      name === 'strap' ? new HeartStrap(() => {}, (news) => said.push(news)) : new Bars(() => {}, () => {}, (news) => said.push(news));
    await device.pair();
    // On the home screen a device that goes to sleep is left alone.
    sim.disconnect(name);
    assert.equal(device.ready, false);
    assert.deepEqual(said, []);
    // The next ride asks for it, once, however often it is told that a ride is open.
    device.hold();
    device.hold();
    assert.match(said[0], /disconnected. Reconnecting/);
    await until(() => device.ready, name + ' did not come back for the ride');
    await until(() => said.length === 2, 'the rider was not told');
    said.length = 0;
    device.free();
    device.hold();
    sim.disconnect(name);
    assert.match(said[0], /disconnected. Reconnecting/);
    await until(() => device.ready, name + ' did not come back');
    await until(() => said.length === 2, 'the rider was not told');
    assert.match(said[1], /reconnected/);
    // Disconnecting it on purpose is final, for the next ride too.
    device.disconnect();
    device.free();
    device.hold();
    await new Promise((r) => setTimeout(r, 700));
    assert.equal(device.ready, false);
    assert.equal(said.length, 2);
  }
});
test('after a reload the devices chosen before are known again, where the app or browser still allows them', async () => {
  const kept = new Map();
  const storage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) };
  const before = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: storage });
  const allowed = navigator.bluetooth.getDevices;
  try {
    const { trainer } = await riding();
    const strap = new HeartStrap();
    await strap.pair();
    await trainer.disconnect();
    sim.disconnect('strap');
    // A new page: new objects, and only what was written down.
    const asked = sim.requests.length;
    const next = [new Trainer(), new HeartStrap(), new Bars(() => {})];
    assert.equal(await recall(...next), true);
    assert.deepEqual(next.map((d) => d.known), [true, true, false]);
    assert.equal(sim.connected(), false); // knowing it is not connecting to it
    await next[0].rejoin();
    await next[1].rejoin();
    assert.ok(next[0].connected && next[0].control && next[1].ready);
    assert.equal(sim.requests.length, asked);
    // A strap the rider disconnects by hand is not called again.
    next[1].disconnect();
    const after = new HeartStrap();
    assert.equal(await recall(after), false);
    assert.equal(after.known, false);
    // Chrome and Edge do not offer this: nothing is known, and nothing fails.
    delete navigator.bluetooth.getDevices;
    const plain = new Trainer();
    assert.equal(await recall(plain), false);
    assert.equal(plain.known, false);
    await next[0].disconnect();
  } finally {
    navigator.bluetooth.getDevices = allowed;
    if (before) Object.defineProperty(globalThis, 'localStorage', before);
    else delete globalThis.localStorage;
  }
});
test('leaving a ride with an unconfirmed release is remembered for the next pairing', async () => {
  const { trainer } = await riding('terrain', { pct: 7 });
  sim.decline = [17, 8];
  await trainer.disconnect();
  assert.ok(trainer.lost.held);
  sim.decline = null;
  sim.writes.length = 0;
  await trainer.pair();
  assert.deepEqual(sim.writes, [[0], LEVEL, [8, 2]]);
  await trainer.disconnect();
  assert.equal(trainer.lost, null);
});
