// Test fixture injected only by the browser test. No live log or Bluetooth radio is used.
(() => {
  const sim = {
    power: 0,
    cadence: 0,
    hr: 117,
    writes: [],
    drop: false,
    decline: null,
    mode: 'normal',
    frames: 0,
    // Zwift service on the trainer: 'ok' answers the greeting, 'silent' never does, 'absent' has no service,
    // 'reject' answers but rejects gear commands. Its writes are kept apart from the FTMS ones.
    zwift: 'ok',
    zwrites: [],
    requests: [],
  };
  const Z = (n) => '0000000' + n + '-19ca-4651-86e5-fa29dcdd09d1';
  const RIDE_ON = [82, 105, 100, 101, 79, 110];
  function view(bytes) {
    return new DataView(Uint8Array.from(bytes).buffer);
  }
  class Characteristic extends EventTarget {
    constructor(id) {
      super();
      this.id = id;
    }
    send(bytes) {
      if (this.enabled) {
        this.value = view(bytes);
        this.dispatchEvent(new Event('characteristicvaluechanged'));
      }
    }
    async startNotifications() {
      this.enabled = true;
      return this;
    }
    async stopNotifications() {
      this.enabled = false;
      return this;
    }
    async readValue() {
      if (this.id === 0x2acc) return view([0, 0, 0, 0, 8, 32, 0, 0]);
      if (this.id === 0x2ad8) return view([20, 0, 0xd0, 7, 1, 0]);
      throw new Error('Unexpected read');
    }
    async writeValueWithResponse(bytes) {
      sim.writes.push([...bytes]);
      setTimeout(() => this.send([128, bytes[0], sim.decline === bytes[0] ? 5 : 1]), 4);
    }
    async writeValueWithoutResponse(bytes) {
      if (this.id !== Z(3)) return;
      const b = [...bytes];
      sim.zwrites.push(b);
      const reply = (out) => setTimeout(() => trainer.send(0xfc82, Z(4), out), 4);
      if (RIDE_ON.every((c, i) => b[i] === c) && sim.zwift !== 'silent') reply([...RIDE_ON, 2, 0]);
      if (sim.zwift === 'reject' && b[0] === 4 && b[1] === 0x2a) reply([0x3e, 8, 4, 16, 5]);
    }
  }
  class Device extends EventTarget {
    constructor(id, name, ids) {
      super();
      Object.assign(this, { id, name });
      this.list = new Map(
        ids.map(([svc, chars]) => [
          svc,
          {
            chars: new Map(chars.map((c) => [c, new Characteristic(c)])),
            async getCharacteristic(id) {
              if (!this.chars.has(id)) throw new Error('No characteristic');
              return this.chars.get(id);
            },
          },
        ]),
      );
      this.gatt = {
        connected: false,
        connect: async () => {
          this.gatt.connected = true;
          return this.gatt;
        },
        disconnect: () => {
          this.gatt.connected = false;
          this.dispatchEvent(new Event('gattserverdisconnected'));
        },
        getPrimaryService: async (id) => {
          if (
            !this.list.has(id) ||
            (sim.mode === 'passive' && id === 0x1826) ||
            (id === 0xfc82 && sim.zwift === 'absent')
          )
            throw new Error('No service');
          return this.list.get(id);
        },
      };
    }
    send(svc, id, bytes) {
      if (this.gatt.connected) this.list.get(svc)?.chars.get(id)?.send(bytes);
    }
  }
  const trainer = new Device('trainer-01', 'KICKR CORE test', [
    [0x1826, [0x2ad9, 0x2acc, 0x2ad8, 0x2ad2]],
    [0x1818, [0x2a63]],
    [0xfc82, [Z(2), Z(3), Z(4)]],
  ]);
  const strap = new Device('strap-01', 'Heart test', [[0x180d, [0x2a37]]]);
  sim.disconnect = () => trainer.gatt.disconnect();
  setInterval(() => {
    if (sim.drop) return;
    sim.frames++;
    const watts = sim.power,
      rpm = sim.cadence;
    trainer.send(0x1826, 0x2ad2, [69, 0, rpm * 2, 0, watts & 255, watts >> 8]);
    trainer.send(0x1818, 0x2a63, [0, 0, watts & 255, watts >> 8]);
    strap.send(0x180d, 0x2a37, [0, sim.hr]);
  }, 100);
  Object.defineProperty(navigator, 'bluetooth', {
    value: {
      requestDevice: async (params) => {
        sim.requests.push(params);
        return params.filters[0].services[0] === 0x180d ? strap : trainer;
      },
      getDevices: async () => [trainer, strap],
    },
    configurable: true,
  });
  window.testBike = sim;
})();
