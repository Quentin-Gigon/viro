// Adapted from Jamie Marsland's MIT-licensed Golden Hour Ride (see ../LICENSE).
// The KICKR and the buttons are independent connections. No controls required for a ride.
import { bt, within, subscribe } from './bluetooth.mjs';
const Z = 0xfc82,
  base = (n) => '0000000' + n + '-19ca-4651-86e5-fa29dcdd09d1';
const obc = (n) => 'd273f68' + n + '-d548-419d-b9d1-fa0472345229';
export function buttonBits(d) {
  if (!d || d.byteLength < 2 || d.getUint8(0) !== 0x23) return null;
  let index = 1,
    bits = 0,
    map = 0xffff;
  const varint = () => {
    let value = 0;
    for (let n = 0; n < 10; n++) {
      const b = d.getUint8(index++);
      if (n < 5) value += (b & 127) * 2 ** (n * 7);
      if (!(b & 128)) return value;
    }
    throw new Error('Invalid field');
  };
  try {
    while (index < d.byteLength) {
      const key = varint(),
        field = key >>> 3;
      if ((key & 7) === 0) {
        const v = varint();
        if (field === 1) map = v;
      } else if ((key & 7) === 2) {
        const length = varint(),
          end = index + length;
        if (end > d.byteLength) return null;
        if (field === 3) {
          let side = 0,
            pull = 0;
          while (index < end) {
            const tag = varint(),
              v = varint();
            if (tag >>> 3 === 1) side = v;
            if (tag >>> 3 === 2) pull = (v >>> 1) ^ -(v & 1);
          }
          if (Math.abs(pull) >= 25) bits |= side === 0 ? 0x10000 : side === 1 ? 0x20000 : 0;
        }
        index = end;
      } else return null;
    }
    return bits | (~map & 0xffff);
  } catch {
    return null;
  }
}
export class Bars {
  // camera is optional: the Zwift Ride Y button cycles the ride camera.
  constructor(button, change, camera = () => {}) {
    this.button = button;
    this.change = change;
    this.camera = camera;
    this.cleanup = [];
    this.reset();
  }
  reset() {
    this.cleanup.splice(0).forEach((fn) => fn());
    this.dev = null;
    this.status = '';
    this.held = 0;
    this.down = new Set();
    this.ready = false;
  }
  disconnect() {
    const d = this.dev;
    this.reset();
    try {
      d?.gatt.disconnect();
    } catch {}
    this.change();
  }
  read(v) {
    const bits = buttonBits(v);
    if (bits === null) return;
    const press = bits & ~this.held;
    this.held = bits;
    this.status = 'Buttons detected';
    if (press & 0x10300) this.button(-1);
    else if (press & 0x23000) this.button(1);
    // Y (0x40) is free: shifting uses only the shifters and paddles.
    if (press & 0x40) this.camera();
    this.change();
  }
  readOpen(v) {
    if (v.byteLength < 3 || v.getUint8(0) !== 1) return;
    for (let i = 1; i + 1 < v.byteLength; i += 2) {
      const id = v.getUint8(i),
        state = v.getUint8(i + 1);
      if (!state) {
        this.down.delete(id);
        continue;
      }
      if (state !== 1 || this.down.has(id)) continue;
      this.down.add(id);
      if (id === 1 || id === 2) this.button(id === 1 ? 1 : -1);
    }
    this.status = 'Buttons detected';
    this.change();
  }
  async pair() {
    const d = await bt().requestDevice({
      filters: [
        { services: [Z] },
        { services: [base(1)] },
        { services: [obc(0)] },
        { namePrefix: 'Zwift' },
        { namePrefix: 'ZWIFT' },
      ],
      optionalServices: [Z, base(1), obc(0)],
    });
    this.disconnect();
    this.dev = d;
    const gone = () => {
      this.reset();
      this.change();
    };
    d.addEventListener('gattserverdisconnected', gone);
    this.cleanup.push(() => d.removeEventListener('gattserverdisconnected', gone));
    try {
      const gatt = await within(d.gatt.connect(), 13000);
      const get = (id) => within(gatt.getPrimaryService(id), 4000).catch(() => null);
      const open = await get(obc(0));
      if (open) {
        await subscribe(open, obc(1), (v) => this.readOpen(v), this.cleanup);
        try {
          const info = await open.getCharacteristic(obc(3)),
            encode = (t) => [t.length, ...new TextEncoder().encode(t)];
          await info.writeValueWithoutResponse(
            Uint8Array.of(4, 1, ...encode('Viro'), ...encode('1.0'), 2, 1, 2),
          );
        } catch {}
      } else {
        const service = (await get(Z)) || (await get(base(1)));
        if (!service)
          throw new Error(
            'These bars are not offering button data. Use the screen, arrow keys or phone instead.',
          );
        await subscribe(service, base(2), (v) => this.read(v), this.cleanup);
        try {
          await subscribe(service, base(4), () => {}, this.cleanup);
        } catch {}
        const rx = await within(service.getCharacteristic(base(3)));
        await within(rx.writeValueWithoutResponse(new TextEncoder().encode('RideOn')));
      }
      this.ready = true;
      this.status ||= 'Press a shifter to test';
      this.change();
    } catch (e) {
      this.disconnect();
      throw e;
    }
  }
}
