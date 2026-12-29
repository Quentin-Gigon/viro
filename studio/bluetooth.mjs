// Viro. FTMS, Cycling Power, CSC and Heart Rate from the Bluetooth SIG profiles.
// Every write goes through one serialized control point. Pairing never changes resistance, with one exception:
// a trainer that dropped while Viro was loading it is eased as soon as it is back (Trainer.settle).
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

/** The iPhone and iPad app lets nothing through while something covers it, such as Control Center. That passes. */
export const covered = (e) => e?.name === 'SecurityError' && /inactive|no longer active/.test(e.message);
export function bluetoothError(e) {
  if (e?.name === 'NotFoundError') return 'Nothing paired. Wake the device and select it from the list.';
  if (covered(e)) return 'Viro has to be in front to reach the trainer.';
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

function remember(role, id) {
  try {
    if (id) localStorage.setItem('sihl-' + role, id);
    else localStorage.removeItem('sihl-' + role);
  } catch {}
}
/**
 * Devices the rider chose before this page was loaded count as chosen on it, where they can still be reached without
 * a new choice. The Viro app allows that. Chrome and Edge do not, unless their experimental flags are on.
 */
export async function recall(...wanted) {
  const missing = wanted.filter((item) => !item.dev && !item.last);
  try {
    const devices = missing.length ? await within(navigator.bluetooth.getDevices(), 3000) : [];
    for (const item of missing) {
      const id = localStorage.getItem('sihl-' + item.role);
      item.last ??= devices.find((device) => device.id === id) || null;
    }
  } catch {}
  return missing.some((item) => item.last);
}

const WAITS = [500, 1500, 3000, 6000, 10000];
/**
 * Keep asking a device that dropped, a little less often each time, until it is back or no longer wanted.
 * The rider chose it earlier, so there is no chooser and no new permission.
 */
export async function comeBack(join, wanted, failed = () => {}, waits = WAITS) {
  for (let n = 0; ; n++) {
    await new Promise((resolve) => setTimeout(resolve, waits[Math.min(n, waits.length - 1)]));
    if (!wanted()) return false;
    try {
      await join();
      return true;
    } catch (e) {
      failed(e);
    }
  }
}
// Connect, but never hold on to a device that answers after everyone stopped waiting for it.
function link(device, ms, wanted) {
  const connecting = device.gatt.connect();
  connecting.then(
    () => {
      if (!wanted()) device.gatt.disconnect();
    },
    () => {},
  );
  return within(connecting, ms);
}

export class Trainer {
  constructor(onChange = () => {}, onDrop = () => {}) {
    this.onChange = onChange;
    this.onDrop = onDrop;
    this.cleanup = [];
    this.readings = {};
    this.times = {};
    this.generation = 0;
    this.controlEpoch = 0;
    this.role = 'trainer';
    this.simulatedGears = false; // the rider's setting: never use virtual shifting
    // A trainer that dropped: { device, control, held, tries, why }. held is what it was doing if Viro had loaded
    // it and no release was confirmed, so it may still be holding that resistance.
    this.lost = null;
    this.asking = null;
    this.last = null; // the trainer the rider chose, for rejoin()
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
  /** Not connected, but chosen earlier: rejoin() reaches it without the chooser. */
  get known() {
    return !this.connected && !!this.last;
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
    this.loaded = false; // between taking control and a confirmed release
    this.releaseFailed = false;
    this.hub = null;
    this.gearIssue = '';
    this.sentRatio = null;
    this.sentIncline = null;
  }
  get held() {
    return this.loaded ? { mode: this.mode, gear: this.sentRatio !== null } : null;
  }
  async pair() {
    if (this.joining) return;
    this.joining = true;
    try {
      const device = await bt().requestDevice({
        filters: [
          { services: [UUID.ftms] },
          { services: [UUID.cp] },
          { namePrefix: 'KICKR' },
          { namePrefix: 'Wahoo' },
        ],
        optionalServices: [UUID.ftms, UUID.cp, UUID.csc, ...ZWIFT_SERVICES],
      });
      this.stopAsking();
      if (this.dev) await this.disconnect();
      await this.join(device);
    } finally {
      this.joining = false;
    }
  }
  /** Connect the trainer chosen earlier once more. The browser asks nothing, so this works from the phone too. */
  async rejoin() {
    if (this.joining || !this.known) return;
    this.joining = true;
    try {
      this.stopAsking();
      await this.join(this.last);
    } finally {
      this.joining = false;
    }
  }
  /** The trainer dropped mid-ride: ask the same one until it is back and eased. False once `wanted` says to stop. */
  async comeBack(wanted, waits) {
    const lost = this.lost;
    if (!lost) return false;
    const turn = (this.asking = {});
    const back = await comeBack(
      async () => {
        await this.join(lost.device);
        if (!lost.control || this.control) return;
        this.leave(lost);
        throw new Error('The trainer is back without resistance control. Close other apps that use it.');
      },
      () => this.asking === turn && wanted(),
      (e) => {
        lost.tries++;
        // Out of reach is what the rider already knows. Anything else is worth telling.
        lost.why = e?.name === 'NetworkError' ? '' : bluetoothError(e);
      },
      waits,
    );
    if (this.asking === turn) this.asking = null;
    return back;
  }
  // Stop asking for a trainer that dropped. What it may still be holding is remembered until it joins again.
  stopAsking() {
    this.asking = null;
    if (this.lost && !this.ready) this.leave(this.lost);
  }
  leave(lost) {
    this.reset();
    this.lost = lost;
    try {
      lost.device.gatt.disconnect();
    } catch {}
  }
  async join(device) {
    const held = this.lost?.device === device ? this.lost.held : null;
    this.reset();
    this.dev = device;
    const gen = this.generation;
    // A newer attempt, a drop or a disconnect ends this one. Nothing it still hears may touch the trainer.
    const current = () => {
      if (gen !== this.generation) throw new Error('The trainer disconnected. Try again.');
    };
    try {
      const gone = () => {
        if (gen !== this.generation) return;
        const was = this.ready && { device, control: this.control, held: this.held, tries: 0, why: '' };
        this.reset();
        if (was) {
          this.lost = was;
          this.onDrop('Trainer disconnected.');
        }
        this.onChange();
      };
      device.addEventListener('gattserverdisconnected', gone);
      this.cleanup.push(() => device.removeEventListener('gattserverdisconnected', gone));
      const server = await link(device, 14000, () => this.dev === device || !!this.asking);
      current();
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
        current();
        if (isData(read, 8)) this.features = read.getUint32(4, true);
        const range = await optional(ftms.getCharacteristic(UUID.range));
        const r = range && (await optional(range.readValue()));
        current();
        if (isData(r, 6)) {
          const min = r.getInt16(0, true),
            max = r.getInt16(2, true),
            step = r.getUint16(4, true);
          if (max > Math.max(min, 30) && step > 0 && step <= 50)
            this.range = [Math.max(0, min), max, step];
        }
        const point = await optional(ftms.getCharacteristic(UUID.control));
        const listening = point && (await optional(point.startNotifications().then(() => true)));
        current();
        if (listening) this.point = new ControlPoint(point);
      }
      // CORE versions differ in whether FTMS includes instantaneous power and cadence.
      const cp = await optional(server.getPrimaryService(UUID.cp));
      if (cp) {
        const cranks = new Cranks();
        cycling = !!(await optional(
          subscribe(cp, UUID.power, (v) => handle(readPower(v, cranks)), this.cleanup),
        ));
      }
      current();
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
      if (held) await this.settle(held);
      if (gen !== this.generation || !device.gatt.connected)
        throw new Error('The trainer disconnected. Try again.');
      this.lost = null;
      this.last = device;
      this.ready = true;
      remember(this.role, device.id);
      this.onChange();
    } catch (e) {
      if (gen === this.generation) {
        this.reset();
        try {
          device.gatt.disconnect();
        } catch {}
      }
      throw e;
    }
  }
  // Viro loaded this trainer and then lost it, so it may still be holding that load. Ease it, and count it as
  // back only once it has confirmed. The rider can then start pedalling again from a level road.
  async settle({ mode, gear }) {
    const point = this.point;
    let eased = false;
    if (point) {
      this.mode = mode;
      if (gear && this.hub?.ready) this.sentRatio = 0; // makes release() reset the virtual gear too
      eased = await point.send([0]).then(
        (ok) => {
          if (!ok || this.point !== point) return false;
          this.claimed = this.engaged = true;
          return this.easy();
        },
        () => false,
      );
    }
    if (!eased) throw new Error('The trainer did not confirm that it let go. Stop pedalling and check it.');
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
      this.engaged = this.loaded = true;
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
    if (!point || this.point !== point || !this.claimed || !this.engaged)
      return !this.releaseFailed && !this.lost?.held;
    const task = this.release(point, stop);
    this.releaseTask = task;
    try {
      const ok = await task;
      if (this.point === point) {
        this.releaseFailed = !ok;
        if (ok) this.loaded = false;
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
      const was = { device: dev, control: this.control, held: this.held, tries: 0, why: '' };
      this.reset();
      this.lost = dev && was.held ? was : null;
      try {
        dev?.gatt.disconnect();
      } catch {}
      this.onChange();
    }
  }
}

/** A device beside the trainer: a heart strap or handlebars. During a ride, one that dropped is asked back. */
export class Accessory {
  // say tells the rider that it dropped and that it is back.
  constructor(role, label, change = () => {}, say = () => {}) {
    this.role = role;
    this.label = label;
    this.change = change;
    this.say = say;
    this.cleanup = [];
    this.keep = false; // a ride is open
    this.asking = null;
    this.last = null; // the one the rider chose, until the rider disconnects it
    this.met = false; // it has been connected on this page
    this.generation = 0;
    this.reset();
  }
  get known() {
    return !this.dev && !!this.last;
  }
  rejoin() {
    return this.join(this.last);
  }
  /** A ride opens. This also brings back a device that dropped since the last one, or was chosen another day. */
  hold() {
    this.keep = true;
    if (this.last && !this.dev && this.asking !== this.last) this.askBack(this.last);
  }
  /** The ride is over: from now on a device that drops is free for other apps. */
  free() {
    this.keep = false;
  }
  reset() {
    this.cleanup.splice(0).forEach((fn) => fn());
    this.generation++;
    this.dev = null;
    this.ready = false;
  }
  disconnect() {
    const dev = this.dev;
    this.asking = this.last = null;
    remember(this.role, null);
    this.reset();
    try {
      dev?.gatt.disconnect();
    } catch {}
    this.change();
  }
  async choose(options) {
    const device = await bt().requestDevice(options);
    this.disconnect();
    await this.join(device);
  }
  // Subclasses find their service here. current() throws once this attempt is out of date.
  async setUp() {}
  async join(device) {
    this.reset();
    this.dev = device;
    const gen = this.generation;
    const current = () => {
      if (gen !== this.generation) throw new Error('The device disconnected. Try again.');
    };
    const gone = () => {
      if (gen !== this.generation) return;
      const ready = this.ready;
      this.reset();
      this.change();
      if (ready && this.keep) this.askBack(device);
    };
    device.addEventListener('gattserverdisconnected', gone);
    this.cleanup.push(() => device.removeEventListener('gattserverdisconnected', gone));
    try {
      const server = await link(device, 13000, () => this.dev === device || this.asking === device);
      current();
      await this.setUp(server, current);
      current();
      this.ready = true;
      this.last = device;
      this.met = true;
      remember(this.role, device.id);
      this.change();
    } catch (e) {
      if (gen === this.generation) {
        this.reset();
        try {
          device.gatt.disconnect();
        } catch {}
        this.change();
      }
      throw e;
    }
  }
  async askBack(device, waits) {
    const again = this.met;
    this.asking = device;
    this.say(this.label + (again ? ' disconnected. Reconnecting…' : ': connecting…'));
    const back = await comeBack(
      () => this.join(device),
      () => this.keep && this.asking === device,
      undefined,
      waits,
    );
    if (this.asking === device) this.asking = null;
    if (back) this.say(this.label + (again ? ' reconnected.' : ' connected.'));
  }
}

export class HeartStrap extends Accessory {
  constructor(change, say) {
    super('strap', 'Heart-rate strap', change, say);
  }
  read(now = performance.now()) {
    return this.dev?.gatt.connected && now - this.at < 7000 ? this.hr : null;
  }
  reset() {
    super.reset();
    this.hr = null;
  }
  pair() {
    return this.choose({ filters: [{ services: [UUID.hr] }], optionalServices: [UUID.hr] });
  }
  async setUp(server, current) {
    const service = await within(server.getPrimaryService(UUID.hr));
    current();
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
  }
}
