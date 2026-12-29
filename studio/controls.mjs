// Adapted from Jamie Marsland's MIT-licensed Golden Hour Ride (see ../LICENSE).
// The KICKR and the buttons are independent connections. No controls required for a ride.
// This file hears the buttons. What each one does is in actions.mjs.
import { Accessory, within, subscribe } from './bluetooth.mjs';
import { ridePresses, openPresses, OPEN_IDS } from './actions.mjs';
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
export class Bars extends Accessory {
  // press({ button, action }) runs once for each button as it goes down. action is null where Viro does nothing.
  constructor(press, change, say) {
    super('bars', 'Handlebars', change, say);
    this.press = press;
  }
  reset() {
    super.reset();
    this.status = '';
    this.held = 0;
    this.down = new Set();
  }
  heard(presses) {
    this.status = 'Buttons detected';
    for (const p of presses) this.press(p);
    this.change();
  }
  read(v) {
    const bits = buttonBits(v);
    if (bits === null) return;
    const fresh = bits & ~this.held;
    this.held = bits;
    this.heard(ridePresses(fresh));
  }
  readOpen(v) {
    if (v.byteLength < 3 || v.getUint8(0) !== 1) return;
    const fresh = [];
    for (let i = 1; i + 1 < v.byteLength; i += 2) {
      const id = v.getUint8(i),
        state = v.getUint8(i + 1);
      if (!state) {
        this.down.delete(id);
        continue;
      }
      if (state !== 1 || this.down.has(id)) continue;
      this.down.add(id);
      fresh.push(id);
    }
    this.heard(openPresses(fresh));
  }
  pair() {
    return this.choose({
      filters: [
        { services: [Z] },
        { services: [base(1)] },
        { services: [obc(0)] },
        { namePrefix: 'Zwift' },
        { namePrefix: 'ZWIFT' },
      ],
      optionalServices: [Z, base(1), obc(0)],
    });
  }
  async setUp(gatt, current) {
    const get = (id) => within(gatt.getPrimaryService(id), 4000).catch(() => null);
    const open = await get(obc(0));
    current();
    if (open) {
      await subscribe(open, obc(1), (v) => this.readOpen(v), this.cleanup);
      try {
        const info = await open.getCharacteristic(obc(3)),
          encode = (t) => [t.length, ...new TextEncoder().encode(t)];
        await info.writeValueWithoutResponse(
          Uint8Array.of(4, 1, ...encode('viro'), ...encode('1'), OPEN_IDS.length, ...OPEN_IDS),
        );
      } catch {}
    } else {
      const service = (await get(Z)) || (await get(base(1)));
      current();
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
    this.status ||= 'Press a button to test';
  }
}
