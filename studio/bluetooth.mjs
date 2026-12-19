// Viro. FTMS, Cycling Power, CSC and Heart Rate from the Bluetooth SIG profiles.
// Every write goes through one serialized control point. Pairing itself never changes resistance.
// Trainers with Zwift's own service also get virtual gears through it (zwift.mjs); FTMS stays the fallback.
import { ZwiftHub, ZWIFT_SERVICES, RATIOS } from './zwift.mjs';
export const UUID = {
  ftms: 0x1826,
  bike: 0x2ad2,
  features: 0x2acc,
  control: 0x2ad9,
  range: 0x2ad8,
  cp: 0x1818,
  power: 0x2a63,
  csc: 0x1816,
  crank: 0x2a5b,
  hr: 0x180d,
  heart: 0x2a37,
};
export const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
const isData = (view, bytes) => view && view.byteLength >= bytes;
const bound = (v, max) => (Number.isFinite(v) && v >= 0 && v <= max ? v : null);
export function readIndoor(view) {
  if (!isData(view, 2)) return {};
  const f = view.getUint16(0, true);
  let i = 2;
  const result = {};
  const take = (size, key, scale = 1, signed = false) => {
    if (key && i + size <= view.byteLength) {
      const value =
        size === 1 ? view.getUint8(i) : signed ? view.getInt16(i, true) : view.getUint16(i, true);
      result[key] = value * scale;
    }
    i += size;
  };
  if (!(f & 1)) take(2, 'wheelSpeed', 1 / 360);
  if (f & 2) take(2);
  if (f & 4) take(2, 'rpm', 0.5);
  if (f & 8) take(2);
  if (f & 16) take(3);
  if (f & 32) take(2);
  if (f & 64) take(2, 'watts', 1, true);
  if (f & 128) take(2);
  if (f & 256) take(5);
  if (f & 512) take(1, 'hr');
  return result;
}

export function readHr(v) {
  if (!isData(v, 2)) return null;
  const f = v.getUint8(0);
  if (f & 4 && !(f & 2)) return null; // contact supported but absent
  return f & 1 ? (isData(v, 3) ? v.getUint16(1, true) : null) : v.getUint8(1);
}

export class Cranks {
  read(view, offset) {
    if (!isData(view, offset + 4)) return null;
    const rev = view.getUint16(offset, true),
      ticks = view.getUint16(offset + 2, true);
    const nr = (rev - this.rev) & 65535,
      nt = (ticks - this.ticks) & 65535;
    const valid = this.ticks != null;
    this.rev = rev;
    this.ticks = ticks;
    if (!valid || !nt || !nr) return null;
    return bound((60 * 1024 * nr) / nt, 250);
  }
}
export function readPower(view, cranks) {
  if (!isData(view, 4)) return {};
  const flags = view.getUint16(0, true);
  const result = { watts: view.getInt16(2, true) };
  if (flags & 32 && cranks) {
    const offset = 4 + (flags & 1 ? 1 : 0) + (flags & 4 ? 2 : 0) + (flags & 16 ? 6 : 0);
    result.rpm = cranks.read(view, offset);
  }
  return result;
}
export function gradeBytes(pct) {
  if (!Number.isFinite(pct)) throw new Error('Missing road slope');
  const data = new Uint8Array([0x11, 0, 0, 0, 0, 32, 11]);
  new DataView(data.buffer).setInt16(3, Math.round(clamp(pct, -5, 8) * 100), true);
  return data;
}
export function powerBytes(watts, limit = 400, range) {
  if (!Number.isFinite(watts) || !Number.isFinite(limit) || limit < 30)
    throw new Error('Invalid power target');
  const [min, max, step] = range || [30, 800, 1];
  const high = Math.min(limit, max, 800);
  if (min > high || step <= 0 || min > max) throw new Error('Power target outside your trainer range');
  const w = min + clamp(Math.round((watts - min) / step), 0, Math.floor((high - min) / step)) * step;
  return Uint8Array.of(5, w & 255, w >> 8);
}
export const within = (
  promise,
  ms = 9000,
  hint = 'No answer. Wake the trainer and close other riding apps.',
) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(hint)), ms);
    promise.then(
      (v) => {
        clearTimeout(timer);
        resolve(v);
      },
      (e) => {
        clearTimeout(timer);
        reject(e);
      },
    );
  });
const errors = {
  2: 'This trainer does not support the selected mode.',
  3: 'The requested setting is outside the trainer range.',
  4: 'The trainer could not apply this setting.',
  5: 'Another app has control. Close it, then reconnect.',
};

export class ControlPoint {
  constructor(characteristic, timeout = 2500) {
    this.c = characteristic;
    this.timeout = timeout;
    this.tail = Promise.resolve();
    this.closed = false;
    this.epoch = 0;
  }
  cancelPending() {
    this.epoch++;
  }
  close() {
    this.closed = true;
    this.cancelPending();
    this.abort?.();
  }
  send(data) {
    const bytes = Uint8Array.from(data),
      epoch = this.epoch;
    const queued = this.tail.then(() => {
      if (this.closed || epoch !== this.epoch) return false;
      return new Promise((resolve, reject) => {
        let replied = false,
          written = false,
          done = false;
        const finish = (error) => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          this.c.removeEventListener('characteristicvaluechanged', receive);
          this.abort = null;
          if (error) reject(error);
          else resolve(true);
        };
        const receive = (e) => {
          const v = e.target.value;
          if (!isData(v, 3) || v.getUint8(0) !== 0x80 || v.getUint8(1) !== bytes[0]) return;
          const result = v.getUint8(2);
          if (result !== 1)
            return finish(
              Object.assign(new Error(errors[result] || 'Trainer declined the command.'), { result }),
            );
          replied = true;
          if (written) finish();
        };
        const timer = setTimeout(
          () => finish(new Error('The trainer did not confirm control. Check other Bluetooth apps.')),
          this.timeout,
        );
        this.abort = () => finish(new Error('Trainer disconnected.'));
        this.c.addEventListener('characteristicvaluechanged', receive);
        Promise.resolve()
          .then(() => this.c.writeValueWithResponse(bytes))
          .then(() => {
            written = true;
            if (replied) finish();
          }, finish);
      });
    });
    this.tail = queued.catch(() => {});
    return queued;
  }
}

export function bluetoothError(e) {
  if (e?.name === 'NotFoundError') return 'Nothing paired. Wake the device and select it from the list.';
  if (e?.name === 'SecurityError' || e?.name === 'NotAllowedError')
    return 'Allow Bluetooth for this site and for Chrome in System Settings.';
  if (e?.name === 'NetworkError')
    return 'Bluetooth lost the device. Wake it and close Zwift or Wahoo, then reconnect.';
  return e?.message || 'Could not connect. Close other riding apps and try again.';
}
export function bt() {
  const b = globalThis.navigator?.bluetooth;
  if (!b?.requestDevice)
    throw new Error('Use Chrome or Edge on a Mac near the trainer. Safari can be your remote.');
  return b;
}

export async function subscribe(service, uuid, callback, cleanups) {
  const ch = await within(service.getCharacteristic(uuid), 4500);
  const on = (e) => callback(e.target.value);
  ch.addEventListener('characteristicvaluechanged', on);
  cleanups.push(() => ch.removeEventListener('characteristicvaluechanged', on));
  await within(ch.startNotifications(), 5000);
  return ch;
}
const optional = (p) => within(p, 3500).catch(() => null);

export class Trainer {
  constructor(onChange = () => {}, onDrop = () => {}) {
    this.onChange = onChange;
    this.onDrop = onDrop;
    this.cleanup = [];
    this.readings = {};
    this.times = {};
    this.generation = 0;
    this.controlEpoch = 0;
    this.simulatedGears = false; // the rider's setting: never use virtual shifting
  }
  // Virtual gears need the Zwift greeting answered and FTMS control as well, so release and fallback stay possible.
  get virtualGears() {
    return !!this.hub?.ready && !this.simulatedGears && this.control;
  }
  get gearing() {
    if (this.virtualGears) return 'Zwift virtual gears';
    if (this.hub?.ready) return 'simulated gears (setting)';
    return 'simulated gears';
  }
  get connected() {
    return !!this.dev?.gatt.connected && !!this.ready;
  }
  get control() {
    return !!this.point && !this.point.closed;
  }
  get lastPower() {
    return this.times.watts ?? -Infinity;
  }
  get name() {
    return this.dev?.name || 'Smart trainer';
  }
  ingest(values, now = performance.now()) {
    for (const [key, raw] of Object.entries(values)) {
      if (!Number.isFinite(raw)) continue;
      const val =
        key === 'watts'
          ? bound(Math.max(0, raw), 3500)
          : key === 'hr'
            ? raw >= 20
              ? bound(raw, 250)
              : null
            : key === 'rpm'
              ? bound(raw, 250)
              : bound(raw, 65);
      if (val === null) continue;
      this.readings[key] = val;
      this.times[key] = now;
    }
    this.onChange();
  }
  read(now = performance.now()) {
    return Object.fromEntries(
      ['watts', 'rpm', 'hr', 'wheelSpeed'].map((k) => [
        k,
        now - (this.times[k] ?? -Infinity) < (k === 'hr' ? 7000 : k === 'rpm' ? 3500 : 3500)
          ? this.readings[k]
          : null,
      ]),
    );
  }
  reset() {
    this.cleanup.splice(0).forEach((fn) => fn());
    this.generation++;
    this.point?.close();
    this.point = null;
    this.ready = false;
    this.active = false;
    this.range = null;
    this.dev = null;
    this.readings = {};
    this.times = {};
    this.mode = 'observe';
    this.lastCmd = '';
    this.features = null;
    this.busy = false;
    this.claimed = false;
    this.controlEpoch++;
    this.releaseTask = null;
    this.engaged = false;
    this.releaseFailed = false;
    this.hub = null;
    this.gearIssue = '';
    this.sentRatio = null;
    this.sentIncline = null;
  }
  async pair(reconnect = false) {
    if (this.joining) return;
    this.joining = true;
    let device;
    try {
      const api = bt();
      if (reconnect && api.getDevices) {
        const id = localStorage.getItem('sihl-trainer');
        device = (await api.getDevices()).find((d) => d.id === id);
        if (!device) throw new Error('Saved trainer unavailable. Choose another trainer to pair again.');
      }
      device ??= await api.requestDevice({
        filters: [
          { services: [UUID.ftms] },
          { services: [UUID.cp] },
          { namePrefix: 'KICKR' },
          { namePrefix: 'Wahoo' },
        ],
        optionalServices: [UUID.ftms, UUID.cp, UUID.csc, ...ZWIFT_SERVICES],
      });
      if (this.dev) await this.disconnect();
      this.reset();
      this.dev = device;
      const gen = this.generation;
      const gone = () => {
        if (gen !== this.generation) return;
        this.reset();
        this.onDrop('Trainer disconnected. Reconnect before resuming.');
        this.onChange();
      };
      device.addEventListener('gattserverdisconnected', gone);
      this.cleanup.push(() => device.removeEventListener('gattserverdisconnected', gone));
      const server = await within(device.gatt.connect(), 14000);
      const ftms = await optional(server.getPrimaryService(UUID.ftms));
      let indoor = false,
        cycling = false;
      const handle = (values) => {
        if (this.generation === gen) this.ingest(values);
      };
      if (ftms) {
        indoor = !!(await optional(
          subscribe(ftms, UUID.bike, (v) => handle(readIndoor(v)), this.cleanup),
        ));
        const f = await optional(ftms.getCharacteristic(UUID.features));
        const read = f && (await optional(f.readValue()));
        if (isData(read, 8)) this.features = read.getUint32(4, true);
        const range = await optional(ftms.getCharacteristic(UUID.range));
        const r = range && (await optional(range.readValue()));
        if (isData(r, 6)) {
          const min = r.getInt16(0, true),
            max = r.getInt16(2, true),
            step = r.getUint16(4, true);
          if (max > Math.max(min, 30) && step > 0 && step <= 50)
            this.range = [Math.max(0, min), max, step];
        }
        const point = await optional(ftms.getCharacteristic(UUID.control));
        if (point && (await optional(point.startNotifications().then(() => true))))
          this.point = new ControlPoint(point);
      }
      // CORE versions differ in whether FTMS includes instantaneous power and cadence.
      const cp = await optional(server.getPrimaryService(UUID.cp));
      if (cp) {
        const cranks = new Cranks();
        cycling = !!(await optional(
          subscribe(cp, UUID.power, (v) => handle(readPower(v, cranks)), this.cleanup),
        ));
      }
      if (!indoor && !cycling)
        throw new Error('No power service found. Select the KICKR, not the handlebars.');
      const csc = await optional(server.getPrimaryService(UUID.csc));
      if (csc) {
        const cranks = new Cranks();
        await optional(
          subscribe(
            csc,
            UUID.crank,
            (v) => {
              if (isData(v, 1) && v.getUint8(0) & 2)
                handle({ rpm: cranks.read(v, 1 + (v.getUint8(0) & 1 ? 6 : 0)) });
            },
            this.cleanup,
          ),
        );
      }
      // Virtual shifting, where the trainer offers it. Any failure leaves simulated gears over FTMS.
      if (this.point && gen === this.generation) {
        try {
          const hub = await ZwiftHub.open(server, this.cleanup);
          if (hub && gen === this.generation) {
            hub.onFail = (why) => {
              if (gen !== this.generation) return;
              this.gearIssue = why;
              this.lastCmd = '';
              this.onChange();
            };
            this.hub = hub;
          }
        } catch (e) {
          if (gen === this.generation) this.gearIssue = e?.message || 'Zwift greeting failed.';
        }
      }
      if (gen !== this.generation || !device.gatt.connected)
        throw new Error('The trainer disconnected. Try again.');
      this.ready = true;
      try {
        localStorage.setItem('sihl-trainer', device.id);
      } catch {}
      this.onChange();
    } catch (e) {
      if (device) {
        this.reset();
        try {
          device.gatt.disconnect();
        } catch {}
      }
      throw e;
    } finally {
      this.joining = false;
    }
  }
  async begin(mode) {
    if (!this.connected) throw new Error('Pair a trainer first.');
    if (mode === 'observe') {
      this.mode = mode;
      return;
    }
    if (!this.control)
      throw new Error('Power only. Use sensor mode or close other training apps and reconnect.');
    const point = this.point,
      epoch = ++this.controlEpoch;
    const current = () => epoch === this.controlEpoch && this.point === point;
    if (this.releaseTask) await this.releaseTask;
    if (!current()) return;
    if (this.releaseFailed) throw new Error('Reconnect the trainer before starting again.');
    this.mode = mode;
    try {
      if (!this.claimed) {
        if (!(await point.send([0])) || !current()) return;
        this.claimed = true;
      }
      // Some trainers accept power and grade but do not implement Start/Resume.
      this.engaged = true;
      try {
        await point.send([7]);
      } catch (e) {
        if (e.result !== 2) throw e;
      }
      if (!current()) return;
      this.active = true;
      this.lastCmd = '';
      this.lastSent = -Infinity;
      this.sentRatio = this.sentIncline = null;
      // Start level and light: the easiest virtual gear, or a flat FTMS slope.
      if (mode !== 'erg')
        await this.adjust({ pct: 0, watts: 60, cap: 100, ratio: this.virtualGears ? RATIOS[0] : null }, true);
    } catch (e) {
      if (current()) {
        await this.easy();
        throw e;
      }
    }
  }
  async adjust({ pct = 0, watts = 60, cap = 400, ratio = null, kg = 75 }, force = false) {
    if (!this.active || this.mode === 'observe' || !this.point || this.busy) return;
    const command = this.mode === 'erg' ? powerBytes(watts, cap, this.range) : gradeBytes(pct);
    const hub = this.mode !== 'erg' && ratio && this.virtualGears ? this.hub : null;
    const key = (hub ? 'zwift:' + ratio + ':' : '') + command.join('.'),
      now = performance.now();
    // A new gear goes at once; the slope is sent at most every 650 ms, as before.
    const shifted = hub && ratio !== this.sentRatio;
    if (!force && (key === this.lastCmd || (!shifted && now - this.lastSent < 650))) return;
    this.busy = true;
    const gen = this.generation;
    try {
      if (hub) {
        // Slope first: the trainer ignores a gear until it has one. Then the gear. FTMS slope is not sent alongside.
        const incline = Math.round(Math.min(8, Math.max(-5, pct)) * 100);
        try {
          if (force || this.sentIncline === null || incline !== this.sentIncline) {
            await hub.incline(incline / 100);
            this.sentIncline = incline;
          }
          if (force || shifted) {
            await hub.gear(ratio, kg);
            this.sentRatio = ratio;
          }
        } catch (e) {
          if (this.generation === gen && this.hub === hub && !hub.failed)
            hub.fail(e?.message || 'Virtual shifting failed.');
          return; // simulated gears take over on the next tick
        }
        if (this.generation === gen) {
          this.lastCmd = key;
          this.lastSent = now;
        }
      } else if ((await this.point.send(command)) && this.generation === gen) {
        this.lastCmd = key;
        this.lastSent = now;
        this.sentRatio = this.sentIncline = null;
      }
    } finally {
      if (this.generation === gen) this.busy = false;
    }
  }
  async easy(stop = false) {
    this.controlEpoch++;
    this.active = false;
    const point = this.point;
    if (this.releaseTask) await this.releaseTask;
    if (!point || this.point !== point || !this.claimed || !this.engaged) return !this.releaseFailed;
    const task = this.release(point, stop);
    this.releaseTask = task;
    try {
      const ok = await task;
      if (this.point === point) {
        this.releaseFailed = !ok;
        if (stop && ok) {
          this.engaged = false;
          this.claimed = false;
        }
      }
      return ok;
    } finally {
      if (this.releaseTask === task) this.releaseTask = null;
    }
  }
  async release(point, stop) {
    point.cancelPending();
    this.lastCmd = '';
    let released = false;
    try {
      released = await point.send(gradeBytes(0));
    } catch {
      if (this.mode === 'erg') {
        try {
          released = await point.send(powerBytes(50, 80, this.range));
        } catch {}
      }
    }
    // After virtual gears, also level the road and drop to the easiest gear on the Zwift service.
    // Those writes are unconfirmed, so only the FTMS replies count as a release.
    const hub = this.hub;
    if (hub?.ready && this.sentRatio !== null) {
      this.sentRatio = this.sentIncline = null;
      try {
        await hub.incline(0);
        await hub.gear(RATIOS[0]);
      } catch {}
    }
    try {
      released = (await point.send([8, stop ? 1 : 2])) || released;
    } catch {}
    return released;
  }
  async disconnect() {
    const dev = this.dev;
    try {
      await this.easy(true);
    } finally {
      this.reset();
      try {
        dev?.gatt.disconnect();
      } catch {}
      this.onChange();
    }
  }
}

export class HeartStrap {
  constructor(change = () => {}) {
    this.change = change;
    this.cleanup = [];
  }
  read(now = performance.now()) {
    return this.dev?.gatt.connected && now - this.at < 7000 ? this.hr : null;
  }
  reset() {
    this.cleanup.splice(0).forEach((fn) => fn());
    this.dev = null;
    this.hr = null;
    this.change();
  }
  disconnect() {
    const dev = this.dev;
    this.reset();
    try {
      dev?.gatt.disconnect();
    } catch {}
  }
  async pair() {
    const device = await bt().requestDevice({
      filters: [{ services: [UUID.hr] }],
      optionalServices: [UUID.hr],
    });
    this.disconnect();
    this.dev = device;
    const gone = () => this.reset();
    device.addEventListener('gattserverdisconnected', gone);
    this.cleanup.push(() => device.removeEventListener('gattserverdisconnected', gone));
    try {
      const server = await within(device.gatt.connect(), 12000);
      const service = await within(server.getPrimaryService(UUID.hr));
      await subscribe(
        service,
        UUID.heart,
        (v) => {
          const hr = readHr(v);
          this.hr = hr >= 20 && hr <= 250 ? hr : null;
          this.at = performance.now();
          this.change();
        },
        this.cleanup,
      );
      this.change();
    } catch (e) {
      this.disconnect();
      throw e;
    }
  }
}
