// No network or hardware. The production JS and Viro modules speak to an in-memory WebKit endpoint.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { randomUUID, webcrypto } from 'node:crypto';
import { createContext, runInContext } from 'node:vm';
import { setImmediate as tick } from 'node:timers/promises';
import { Trainer, HeartStrap, UUID, recall } from '../../studio/bluetooth.mjs';
import { Bars } from '../../studio/controls.mjs';
import { buildFit, buildTcx } from '../../studio/export.mjs';
import { download } from '../../studio/ui.mjs';

const source = readFileSync(new URL('../Ride/Bluetooth.js', import.meta.url), 'utf8');
const origin = 'https://ride.example:8443';
// Node gives custom schemes a "null" origin. WebKit reports viro://app, so state it here.
const app = { protocol: 'viro:', origin: 'viro://app' };
const uuid = id => id.toString(16).padStart(8, '0') + '-0000-1000-8000-00805f9b34fb';
const b64 = data => Buffer.from(data).toString('base64');
const bytes = msg => [...Buffer.from(msg.data, 'base64')];

function page({ location = origin, child = false, respond, trusted = origin } = {}) {
  const calls = [];
  const navigator = { userActivation: { isActive: true } };
  const document = {
    body: { append() {} }, addEventListener() {}, createElement() { return new Anchor(); }
  };
  class Anchor {
    constructor() { this.ownerDocument = document; }
    click() { this.original = true; }
    remove() {}
  }
  class LocalURL extends URL {
    static createObjectURL() { return 'blob:' + location + '/' + randomUUID(); }
    static revokeObjectURL() {}
  }
  const context = createContext({
    document, navigator, location: typeof location === 'string' ? new URL(location) : location, crypto: webcrypto, URL: LocalURL,
    Event, EventTarget, DOMException, Blob, ArrayBuffer, DataView, Uint8Array, btoa, atob,
    HTMLAnchorElement: Anchor, setTimeout: callback => callback(),
    webkit: { messageHandlers: { ride: { postMessage: async msg => {
      assert.ok(!Object.values(msg).includes(undefined), 'WebKit requires serializable payloads');
      calls.push(structuredClone(msg));
      return respond?.(msg, context);
    } } } }
  });
  context.window = context;
  context.top = child ? {} : context;
  runInContext(source + '(' + JSON.stringify(trusted) + ');', context);
  return { context, navigator, calls, document, Anchor };
}

test('only a trusted main document gets the bridge', () => {
  for (const config of [{ child: true }, { location: 'https://ride.example' },
    { location: 'https://ride.example.other:8443' }, { location: 'http://ride.example:8443' }]) {
    const { navigator, context } = page(config);
    assert.equal(navigator.bluetooth, undefined);
    assert.equal(context.__rideBluetoothEvent, undefined);
  }
});

test('the copy of Viro inside the app gets the bridge at viro://app and nowhere else', () => {
  assert.equal(typeof page({ location: app, trusted: 'viro://app' }).navigator.bluetooth?.requestDevice, 'function');
  for (const config of [
    { location: app, trusted: 'viro://app', child: true },
    { location: origin, trusted: 'viro://app' },
    { location: { protocol: 'viro:', origin: 'viro://other' }, trusted: 'viro://app' },
    { location: { protocol: 'https:', origin: 'viro://app' }, trusted: 'viro://app' },
    { location: { protocol: 'viro:', origin }, trusted: origin },
    { location: app, trusted: origin },
  ]) {
    assert.equal(page(config).navigator.bluetooth, undefined);
  }
});

test('activation, filter validation, cancellation and explicit service grants', async () => {
  const { navigator, calls } = page({ respond() { throw new Error('NotFoundError|Pairing cancelled.'); } });
  const request = options => navigator.bluetooth.requestDevice(options);
  const filters = [{ services: ['cycling_power'] }, { namePrefix: 'KICKR' }];
  navigator.userActivation.isActive = false;
  await assert.rejects(request({ filters }), { name: 'SecurityError' });
  navigator.userActivation.isActive = true;
  await assert.rejects(request({ acceptAllDevices: true }), { name: 'TypeError' });
  await assert.rejects(request({ filters: [{ services: ['bad'] }] }), { name: 'TypeError' });
  await assert.rejects(request({ filters: [{ manufacturerData: [{ companyIdentifier: 1, dataPrefix: [2] }] }] }), { name: 'TypeError' });
  assert.equal(calls.length, 0);
  await assert.rejects(request({ filters, optionalServices: [UUID.ftms, UUID.csc] }), { name: 'NotFoundError' });
  assert.deepEqual(calls[0].filters, [{ services: [uuid(UUID.cp)] }, { namePrefix: 'KICKR' }]);
  assert.deepEqual(calls[0].optionalServices, [uuid(UUID.ftms), uuid(UUID.csc)]);
});

test('GATT, DataView boundaries, notifications, removal and stale events after reconnect', async () => {
  let epoch = 0;
  const { navigator, calls, context } = page({ respond({ command }) {
    if (command === 'requestDevice') return { name: 'Mock trainer', id: 'test' };
    if (command === 'connect') return String(++epoch);
    if (command === 'read') return b64([4, 3, 2, 1]);
  } });
  const dev = await navigator.bluetooth.requestDevice({ filters: [{ services: [UUID.ftms] }] });
  assert.equal(dev.name, 'Mock trainer');
  assert.equal(dev.id, 'test');
  assert.equal(dev.gatt.connected, false);
  const [server, second] = await Promise.all([dev.gatt.connect(), dev.gatt.connect()]);
  assert.equal(second, server);
  assert.equal(calls.filter(x => x.command === 'connect').length, 1);
  assert.equal(dev.gatt.connected, true);
  const svc = await server.getPrimaryService(UUID.ftms);
  const char = await svc.getCharacteristic('fitness_machine_control_point');
  assert.equal(await svc.getCharacteristic(UUID.control), char);
  assert.equal(await char.startNotifications(), char);
  assert.equal((await char.readValue()).getUint32(0, true), 0x01020304);
  let notifications = 0, disconnected = 0;
  const handler = event => { notifications++; assert.equal(event.target.value.getUint8(0), 128); };
  char.addEventListener('characteristicvaluechanged', handler);
  dev.addEventListener('gattserverdisconnected', () => disconnected++);
  const emit = (token, type = 'value') => context.__rideBluetoothEvent(token,
    { id: dev.id, epoch: '1', service: '1826', characteristic: '2AD9', type, data: b64([128, 0, 1]) });
  emit('another-page');
  emit(calls[0].session);
  char.removeEventListener('characteristicvaluechanged', handler);
  emit(calls[0].session);
  assert.equal(notifications, 1);
  assert.equal(await char.stopNotifications(), char);
  const buffer = Uint8Array.of(55, 5, 90, 0, 66);
  await char.writeValueWithResponse(new DataView(buffer.buffer, 1, 3));
  assert.deepEqual(bytes(calls.at(-1)), [5, 90, 0]);
  await char.writeValueWithoutResponse(buffer.subarray(2, 4));
  assert.deepEqual(bytes(calls.at(-1)), [90, 0]);
  await assert.rejects(char.writeValueWithResponse(new Uint8Array(513)), { name: 'InvalidModificationError' });
  await assert.rejects(char.writeValueWithResponse([0]), { name: 'TypeError' });
  dev.gatt.disconnect();
  assert.equal(dev.gatt.connected, false);
  assert.equal(disconnected, 1);
  await server.connect();
  emit(calls[0].session, 'disconnected');
  assert.equal(server.connected, true);
  assert.equal(disconnected, 1);
  await assert.rejects(char.readValue(), { name: 'NetworkError' });
  context.__rideBluetoothEvent(calls[0].session, { id: dev.id, type: 'disconnected', epoch: '2' });
  assert.equal(server.connected, false);
  assert.equal(disconnected, 2);
});

test('a cancelled connection cannot be revived by a late successful reply', async () => {
  let finish;
  const { navigator } = page({ respond({ command }) {
    if (command === 'requestDevice') return { id: 'test', name: 'Test' };
    if (command === 'connect') return new Promise(resolve => { finish = resolve; });
  } });
  const dev = await navigator.bluetooth.requestDevice({ filters: [{ services: [UUID.cp] }] });
  const connect = dev.gatt.connect();
  dev.gatt.disconnect();
  finish('too-late');
  await assert.rejects(connect, { name: 'AbortError' });
  assert.equal(dev.gatt.connected, false);
});

// zwift: 'absent' (no Zwift service on the trainer), 'silent' (never answers the greeting) or 'answer'.
// site: { location, trusted } of the page. paired: what the app gives its own pages back after a reload.
function simulatedWebKit(t, { powerOnly = false, openBike = false, zwift = 'absent', site = {}, paired = [] } = {}) {
  const simulation = page({ ...site, respond(request, context) {
    const { command, service, characteristic, optionalServices, id, epoch, session } = request;
    if (command === 'getDevices') return paired.map(role => ({ id: role, name: 'Synthetic ' + role }));
    if (command === 'requestDevice') {
      const role = optionalServices.includes(uuid(UUID.hr)) ? 'strap' : optionalServices.includes(uuid(UUID.cp)) ? 'trainer' : 'bars';
      return { id: role, name: 'Synthetic ' + role };
    }
    if (command === 'connect') return id + '-epoch';
    if (command === 'service' && id === 'trainer' && zwift === 'absent' && (service === uuid(0xfc82) || service.startsWith('00000001-19ca'))) {
      throw new Error('NotFoundError|Service unavailable.');
    }
    if (command === 'writeNoResponse' && zwift === 'answer' && bytes(request)[0] === 82) {
      setTimeout(() => context.__rideBluetoothEvent(session, { type: 'value', id, epoch, service,
        characteristic: '00000004-19ca-4651-86e5-fa29dcdd09d1', data: b64([82, 105, 100, 101, 79, 110, 2, 0]) }), 2);
    }
    if (command === 'service' && ((powerOnly && service !== uuid(UUID.cp)) || (!openBike && service.startsWith('d273f680')))) {
      throw new Error('NotFoundError|Service unavailable.');
    }
    if (command === 'read') return characteristic === uuid(UUID.range) ? b64([30, 0, 144, 1, 5, 0]) : b64(Array(8).fill(0));
    if (command === 'write') {
      context.__rideBluetoothEvent(session, { type: 'value', id, epoch, service, characteristic, data: b64([128, bytes(request)[0], 1]) });
    }
  } });
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { value: simulation.navigator, configurable: true });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'navigator', previous);
    else delete globalThis.navigator;
  });
  const event = (id, service, characteristic, value) =>
    simulation.context.__rideBluetoothEvent(simulation.calls[0].session, {
      type: 'value', id, epoch: id + '-epoch', service, characteristic, data: b64(value)
    });
  return { ...simulation, event };
}

test('Viro trainer and strap can pair independently, receive values and release control', async t => {
  const { calls, event } = simulatedWebKit(t);
  const trainer = new Trainer(), strap = new HeartStrap();
  await trainer.pair();
  await strap.pair();
  assert.ok(trainer.connected && trainer.control);
  assert.deepEqual(trainer.range, [30, 400, 5]);
  assert.equal(calls.filter(x => x.command.startsWith('write')).length, 0, 'pairing must not send a write');
  assert.equal(trainer.virtualGears, false);
  event('trainer', '1826', '2AD2', [0x44, 0, 0, 0, 150, 0, 100, 0]);
  event('strap', '180D', '2A37', [0, 101]);
  assert.equal(trainer.read().watts, 100);
  assert.equal(trainer.read().rpm, 75);
  assert.equal(strap.read(), 101);
  event('trainer', '1816', '2A5B', [2, 0, 0, 0, 0]);
  event('trainer', '1816', '2A5B', [2, 1, 0, 0, 4]);
  assert.equal(trainer.read().rpm, 60);
  await trainer.begin('erg');
  await trainer.adjust({ watts: 150, cap: 200 }, true);
  await trainer.disconnect();
  const writes = calls.filter(x => x.command === 'write');
  assert.deepEqual(writes.map(w => bytes(w)[0]), [0, 7, 5, 17, 8]);
  assert.deepEqual(bytes(writes[2]), [5, 150, 0]);
  assert.equal(trainer.connected, false);
  assert.equal(strap.read(), 101);
  strap.disconnect();
  assert.equal(strap.read(), null);
});

test('the app gives its own page the devices paired before it was loaded, and Viro needs no pairing sheet', async t => {
  assert.equal(page().navigator.bluetooth.getDevices, undefined, 'a page from a server has to ask again');
  const { calls, navigator } = simulatedWebKit(t, { site: { location: app, trusted: 'viro://app' }, paired: ['trainer', 'strap'] });
  const before = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const kept = new Map([['sihl-trainer', 'trainer'], ['sihl-strap', 'strap'], ['sihl-bars', 'forgotten by the app']]);
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: key => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, value), removeItem: key => kept.delete(key)
  } });
  t.after(() => before ? Object.defineProperty(globalThis, 'localStorage', before) : delete globalThis.localStorage);
  const said = [], trainer = new Trainer(), strap = new HeartStrap(() => {}, news => said.push(news)), bars = new Bars(() => {});
  assert.equal(await recall(trainer, strap, bars), true);
  assert.deepEqual([trainer.known, strap.known, bars.known], [true, true, false]);
  assert.deepEqual(calls.map(x => x.command), ['getDevices'], 'remembering a device does not connect it');
  await trainer.rejoin();
  strap.hold(); // a ride opens
  for (let n = 0; n < 200 && said.length < 2; n++) await new Promise(resolve => setTimeout(resolve, 10));
  assert.deepEqual(said, ['Heart-rate strap: connecting…', 'Heart-rate strap connected.']);
  assert.ok(trainer.connected && trainer.control && strap.ready);
  assert.equal(calls.filter(x => x.command === 'requestDevice' || x.command.startsWith('write')).length, 0);
  // The same device, whether it was remembered or chosen again.
  assert.equal((await navigator.bluetooth.getDevices())[0], trainer.dev);
  assert.equal(await navigator.bluetooth.requestDevice({ filters: [{ services: [UUID.ftms] }], optionalServices: [UUID.cp] }), trainer.dev);
  strap.disconnect();
  strap.free();
  assert.deepEqual([...kept.keys()], ['sihl-trainer', 'sihl-bars'], 'disconnecting the strap by hand forgets it');
  await trainer.disconnect();
});

test('Viro virtual shifting through the native bridge: greeting at pairing, gears only once riding', async t => {
  const { calls } = simulatedWebKit(t, { zwift: 'answer' });
  const trainer = new Trainer();
  await trainer.pair();
  assert.ok(trainer.virtualGears, trainer.gearIssue);
  assert.ok(calls.find(x => x.command === 'requestDevice').optionalServices.includes(uuid(0xfc82)));
  const writes = () => calls.filter(x => x.command.startsWith('write'));
  // Pairing greets the Zwift service only: no FTMS write and nothing that sets resistance.
  assert.deepEqual(writes().map(w => [w.command, w.characteristic, bytes(w)[0]]), [
    ['writeNoResponse', '00000003-19ca-4651-86e5-fa29dcdd09d1', 82],
    ['writeNoResponse', '00000003-19ca-4651-86e5-fa29dcdd09d1', 0x41]]);
  await trainer.begin('terrain');
  await trainer.adjust({ pct: 2, ratio: 2.4, kg: 70 });
  const z = writes().filter(w => w.command === 'writeNoResponse').map(bytes);
  assert.ok(z.some(b => b[0] === 4 && b[1] === 0x22) && z.some(b => b[0] === 4 && b[1] === 0x2a));
  assert.deepEqual(writes().filter(w => w.command === 'write').map(w => bytes(w)[0]), [0, 7]);
  await trainer.disconnect();
});

test('Viro keeps simulated gears when the trainer ignores the Zwift greeting', async t => {
  simulatedWebKit(t, { zwift: 'silent' });
  const trainer = new Trainer();
  await trainer.pair();
  assert.ok(trainer.connected && trainer.control && !trainer.virtualGears);
  assert.match(trainer.gearIssue, /did not answer/);
  await trainer.disconnect();
});

test('Viro cycling-power fallback works without the FTMS service', async t => {
  const { event } = simulatedWebKit(t, { powerOnly: true });
  const trainer = new Trainer();
  await trainer.pair();
  assert.ok(trainer.connected && !trainer.control);
  event('trainer', '1818', '2A63', [0, 0, 168, 0]);
  assert.equal(trainer.read().watts, 168);
  await trainer.disconnect();
});

for (const openBike of [false, true]) test('Viro handlebar setup uses ' + (openBike ? 'OpenBikeControl' : 'Ride UUIDs'), async t => {
  const { calls, event } = simulatedWebKit(t, { openBike });
  const presses = [];
  const bars = new Bars(value => presses.push(value), () => {});
  await bars.pair();
  assert.equal(bars.ready, true);
  const write = calls.find(x => x.command === 'writeNoResponse');
  if (openBike) {
    assert.equal(write.characteristic, 'd273f683-d548-419d-b9d1-fa0472345229');
    event('bars', 'd273f680-d548-419d-b9d1-fa0472345229', 'd273f681-d548-419d-b9d1-fa0472345229', [1, 1, 1]);
    assert.deepEqual(presses, [{ button: '', action: 'up' }]);
  } else {
    assert.equal(write.service, uuid(0xfc82));
    assert.equal(Buffer.from(write.data, 'base64').toString(), 'RideOn');
  }
  bars.disconnect();
});

test('Viro FIT, TCX and ZWO downloads survive immediate URL revocation and reject foreign links', async () => {
  const { calls, context, Anchor } = page();
  const start = Date.UTC(2025, 0, 1);
  const ride = {
    startedAt: start, endedAt: start + 1000, elapsed: 1, distance: 3,
    samples: [{ at: start + 1000, t: 1, distance: 3, speed: 3 }]
  };
  const click = runInContext('(' + download.toString() + ')', context);
  for (const [value, filename] of [[buildFit(ride), 'Zürich-test.fit'], [buildTcx(ride), 'test.tcx'], ['<workout_file/>', 'test.zwo']]) {
    click(value, 'application/octet-stream', filename);
    await tick();
    const response = calls.at(-1);
    assert.equal(response.command, 'share');
    assert.equal(response.name, filename);
    assert.equal(response.data, b64(value));
    assert.ok(response.source.startsWith('blob:' + origin + '/'));
  }
  const detached = new Anchor();
  detached.download = 'test.tcx';
  detached.href = 'https://other.example/not-allowed.tcx';
  detached.click();
  await tick();
  assert.equal(calls.at(-1).command, 'shareFailed');
  detached.download = 'test.pdf';
  detached.click();
  assert.equal(detached.original, true);
});
