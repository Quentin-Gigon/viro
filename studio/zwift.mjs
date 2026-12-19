// Viro. Zwift-style virtual shifting for trainers that expose Zwift's own Bluetooth service
// (Zwift Hub, and KICKR CORE units sold for Zwift virtual shifting).
//
// Written for Viro from public descriptions of the reverse-engineered protocol. No code from other projects is
// included. The trainer is told a gear ratio and the road slope; it works out the resistance itself.
// FTMS stays connected alongside: ERG, the release on pause and the fallback all use FTMS.
//
// The greeting is "RideOn" 02 01 on the command characteristic (…0003); the trainer answers "RideOn…" on …0004.
// Trainers use no encryption, unlike Zwift Play controllers. Every other message is one opcode byte, then a protobuf body:
//   0x04 command   field 4 simulation { 1 wind ×100 m/s, 2 incline ×100, both zigzag; 3 CdA ×10000; 4 Crr ×100000 }
//                  field 5 physical   { 2 gear ratio ×10000; 4 bike mass ×100 kg; 5 rider mass ×100 kg }
//   0x00 request   field 1 which report (520: current settings). Sent after a gear change, as Zwift does.
//   0x41 info      sent once after the greeting ("41 08 05").
//   0x3E result    from the trainer, e.g. 3E 08 04 10 05: command 0x04 rejected.
// Trainers ignore a gear until they have had a slope, so the slope always goes first.
// No imports: bluetooth.mjs imports this module.
const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
const within = (promise, ms, hint = 'No answer from the trainer.') =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(hint)), ms);
    Promise.resolve(promise).then(
      (v) => (clearTimeout(timer), resolve(v)),
      (e) => (clearTimeout(timer), reject(e)),
    );
  });

const zid = (n) => '0000000' + n + '-19ca-4651-86e5-fa29dcdd09d1';
// Public sources list the long service id for trainers and 16-bit FC82 for some others. Viro accepts either.
export const ZWIFT = { service: 0xfc82, legacy: zid(1), async: zid(2), sync: zid(3), reply: zid(4) };
export const ZWIFT_SERVICES = [ZWIFT.service, ZWIFT.legacy];

// 24 virtual gear ratios, easiest first: the table public virtual-shifting tools report for Zwift. Zwift starts in 12.
export const RATIOS = [
  0.75, 0.87, 0.99, 1.11, 1.23, 1.38, 1.53, 1.68, 1.86, 2.04, 2.22, 2.4, 2.61, 2.82, 3.03, 3.24, 3.49, 3.74,
  3.99, 4.24, 4.54, 4.84, 5.14, 5.49,
];
export const START_GEAR = 12;

const HELLO = [...'RideOn'].map((c) => c.charCodeAt(0));
const OP_COMMAND = 0x04,
  OP_RESULT = 0x3e;
export const GREETING = Uint8Array.from([...HELLO, 0x02, 0x01]);
export const INFO = Uint8Array.of(0x41, 0x08, 0x05);
export const SETTINGS_REQUEST = Uint8Array.of(0x00, 0x08, 0x88, 0x04);

export function varint(n) {
  let v = Math.max(0, Math.floor(n));
  const out = [];
  while (v >= 0x80) {
    out.push((v % 0x80) | 0x80);
    v = Math.floor(v / 0x80);
  }
  out.push(v);
  return out;
}
export const zigzag = (n) => (n >= 0 ? 2 * n : -2 * n - 1);
const field = (number, value) => [(number << 3) | 0, ...varint(value)];
const nested = (number, body) => [(number << 3) | 2, ...varint(body.length), ...body];

export function gearBytes(ratio, riderKg = 75, bikeKg = 9) {
  if (!Number.isFinite(ratio) || ratio < 0.5 || ratio > 6) throw new Error('Gear ratio out of range');
  const body = [
    ...field(2, Math.round(ratio * 10000)),
    ...field(4, Math.round(clamp(bikeKg, 5, 30) * 100)),
    ...field(5, Math.round(clamp(Number.isFinite(riderKg) ? riderKg : 75, 30, 200) * 100)),
  ];
  return Uint8Array.from([OP_COMMAND, ...nested(5, body)]);
}
// Same limits as the FTMS slope: −5 % to +8 %. Drag and rolling resistance match the FTMS message.
export function inclineBytes(pct) {
  if (!Number.isFinite(pct)) throw new Error('Missing road slope');
  const body = [
    ...field(1, 0),
    ...field(2, zigzag(Math.round(clamp(pct, -5, 8) * 100))),
    ...field(3, 5100),
    ...field(4, 400),
  ];
  return Uint8Array.from([OP_COMMAND, ...nested(4, body)]);
}

const starts = (view, bytes) =>
  view && view.byteLength >= bytes.length && bytes.every((b, i) => view.getUint8(i) === b);
// A result message rejecting one of our commands. Only status 5 has been seen; 0 and 1 are read as success.
export function rejected(view) {
  if (!view || view.byteLength < 3 || view.getUint8(0) !== OP_RESULT) return false;
  let op = null,
    status = 0;
  for (let i = 1; i + 1 < view.byteLength; i += 2) {
    const tag = view.getUint8(i),
      v = view.getUint8(i + 1);
    if (v & 0x80) break;
    if (tag === 0x08) op = v;
    if (tag === 0x10) status = v;
  }
  return op === OP_COMMAND && status > 1;
}

export class ZwiftHub {
  constructor(sync, timeout = 2500) {
    this.sync = sync;
    this.timeout = timeout;
    this.tail = Promise.resolve();
    this.ready = false;
    this.failed = false;
    this.withResponse = false;
    this.heard = 0;
  }
  // Find the service, greet the trainer and wait for its answer. Null if any step fails: simulated gears then.
  static async open(server, cleanups, timeout = 3000) {
    let service = null;
    for (const id of ZWIFT_SERVICES) {
      service = await within(server.getPrimaryService(id), 3000).catch(() => null);
      if (service) break;
    }
    if (!service) return null;
    const sync = await within(service.getCharacteristic(ZWIFT.sync), 3000);
    const hub = new ZwiftHub(sync);
    let greeted;
    const answered = new Promise((resolve) => (greeted = resolve));
    const listen = async (id) => {
      const ch = await within(service.getCharacteristic(id), 3000).catch(() => null);
      if (!ch) return;
      const on = (e) => {
        const v = e.target.value;
        if (starts(v, HELLO)) greeted(true);
        else if (v?.byteLength && v.getUint8(0) === 0x03) hub.heard = performance.now();
        else if (rejected(v)) hub.reject();
      };
      ch.addEventListener('characteristicvaluechanged', on);
      cleanups.push(() => ch.removeEventListener('characteristicvaluechanged', on));
      await within(ch.startNotifications(), 3000).catch(() => {});
    };
    await listen(ZWIFT.reply);
    await listen(ZWIFT.async);
    await hub.write(GREETING);
    await within(answered, timeout, 'The trainer did not answer the Zwift greeting.');
    await hub.write(INFO);
    hub.ready = true;
    return hub;
  }
  // Writes go one at a time, without response as Zwift sends them, or with response where that is all the
  // characteristic takes. A later rejection from the trainer fails the next write.
  write(bytes) {
    const data = Uint8Array.from(bytes);
    const queued = this.tail.then(async () => {
      if (this.failed) throw new Error(this.why || 'Zwift service unavailable');
      const p = this.sync.properties;
      if (p && !p.writeWithoutResponse && p.write) this.withResponse = true;
      if (!this.withResponse) {
        try {
          return await within(this.sync.writeValueWithoutResponse(data), this.timeout);
        } catch (e) {
          if (e?.name !== 'NotSupportedError') throw e;
          this.withResponse = true;
        }
      }
      return within(this.sync.writeValueWithResponse(data), this.timeout);
    });
    this.tail = queued.catch(() => {});
    return queued;
  }
  async gear(ratio, riderKg) {
    await this.write(gearBytes(ratio, riderKg));
    await this.write(SETTINGS_REQUEST);
  }
  incline(pct) {
    return this.write(inclineBytes(pct));
  }
  reject() {
    this.fail('The trainer rejected a virtual gear.');
  }
  fail(why = 'The trainer stopped answering on its Zwift service.') {
    if (!this.failed) this.why = why;
    this.failed = true;
    this.ready = false;
    this.onFail?.(this.why);
  }
}
