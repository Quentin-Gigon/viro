// WKUserScript, document start, main frame only. Swift supplies the configured origin as JSON.
(function installRideBridge(trustedOrigin) {
  'use strict';
  // Either the owner's HTTPS server or the copy of Viro inside the app (viro://app).
  const scheme = trustedOrigin === 'viro://app' ? 'viro:' : 'https:';
  const trusted = () => window === window.top && location.protocol === scheme && location.origin === trustedOrigin;
  if (!trusted()) return;

  const transport = window.webkit.messageHandlers.ride;
  const session = crypto.randomUUID();
  const devices = new Map();
  const exception = (name, message) => new DOMException(message, name);

  async function send(command, payload = {}) {
    if (!trusted()) throw exception('SecurityError', 'Untrusted document.');
    try {
      return await transport.postMessage({ command, session, ...payload });
    } catch (error) {
      const match = /^([a-zA-Z]+Error)\|(.+)$/.exec(error.message || '');
      if (match) throw exception(match[1], match[2]);
      throw exception('NetworkError', 'The ride connection was interrupted.');
    }
  }

  const serviceNames = {
    fitness_machine: 0x1826, cycling_power: 0x1818, heart_rate: 0x180d,
    cycling_speed_and_cadence: 0x1816, device_information: 0x180a, battery_service: 0x180f
  };
  const characteristicNames = {
    fitness_machine_feature: 0x2acc, indoor_bike_data: 0x2ad2, supported_power_range: 0x2ad8,
    fitness_machine_control_point: 0x2ad9, fitness_machine_status: 0x2ada,
    cycling_power_measurement: 0x2a63, cycling_power_feature: 0x2a65,
    heart_rate_measurement: 0x2a37, csc_measurement: 0x2a5b, csc_feature: 0x2a5c,
    battery_level: 0x2a19, firmware_revision_string: 0x2a26, manufacturer_name_string: 0x2a29
  };

  function uuid(input, aliases) {
    let value = input;
    if (typeof value === 'string') {
      value = value.toLowerCase();
      if (/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/.test(value)) return value;
      if (/^(?:0x)?(?:[a-f\d]{4}|[a-f\d]{8})$/.test(value)) value = parseInt(value, 16);
      else if (aliases && Object.hasOwn(aliases, value)) value = aliases[value];
    }
    if (!Number.isInteger(value) || value < 0 || value > 0xffffffff) throw new TypeError('Invalid Bluetooth UUID');
    return value.toString(16).padStart(8, '0') + '-0000-1000-8000-00805f9b34fb';
  }
  const serviceID = id => uuid(id, serviceNames);
  const characteristicID = id => uuid(id, characteristicNames);

  function encode(bytes) {
    const chunks = [];
    for (let offset = 0; offset < bytes.length; offset += 0x4000) {
      chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + 0x4000)));
    }
    return btoa(chunks.join(''));
  }

  function view(encoded) {
    const buffer = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
    return new DataView(buffer.buffer);
  }

  function writeData(input) {
    if (!(input instanceof ArrayBuffer) && !ArrayBuffer.isView(input)) throw new TypeError('Expected a BufferSource');
    if (input.byteLength < 1 || input.byteLength > 512) {
      throw exception('InvalidModificationError', 'Bluetooth writes require 1 to 512 bytes.');
    }
    const bytes = ArrayBuffer.isView(input)
      ? new Uint8Array(input.buffer, input.byteOffset, input.byteLength)
      : new Uint8Array(input);
    return encode(bytes);
  }

  function requireConnection(server, epoch) {
    if (!epoch || epoch !== server.epoch) throw exception('NetworkError', 'Reconnect and discover this service again.');
  }

  class BluetoothRemoteGATTCharacteristic extends EventTarget {
    constructor(service, id) {
      super();
      this.service = service;
      this.uuid = id;
      this.value = null;
    }
    async perform(command, data) {
      const { server, epoch, uuid: service } = this.service;
      requireConnection(server, epoch);
      const request = { id: server.device.id, epoch, service, characteristic: this.uuid };
      if (data !== undefined) request.data = data;
      const result = await send(command, request);
      requireConnection(server, epoch);
      return result;
    }
    async startNotifications() { await this.perform('start'); return this; }
    async stopNotifications() { await this.perform('stop'); return this; }
    async readValue() {
      this.value = view(await this.perform('read'));
      return this.value;
    }
    async writeValueWithResponse(input) { await this.perform('write', writeData(input)); }
    async writeValueWithoutResponse(input) { await this.perform('writeNoResponse', writeData(input)); }
  }

  class BluetoothRemoteGATTService {
    constructor(server, id) {
      this.server = server;
      this.device = server.device;
      this.uuid = id;
      this.epoch = server.epoch;
      this.isPrimary = true;
      this.characteristics = new Map();
    }
    async getCharacteristic(input) {
      const characteristic = characteristicID(input);
      const { server, epoch } = this;
      requireConnection(server, epoch);
      if (!this.characteristics.has(characteristic)) {
        await send('characteristic', { id: this.device.id, epoch, service: this.uuid, characteristic });
        requireConnection(server, epoch);
        if (!this.characteristics.has(characteristic)) {
          this.characteristics.set(characteristic, new BluetoothRemoteGATTCharacteristic(this, characteristic));
        }
      }
      return this.characteristics.get(characteristic);
    }
  }

  class BluetoothRemoteGATTServer {
    constructor(device) {
      this.device = device;
      this.services = new Map();
      this.epoch = null;
      this.pending = null;
    }
    get connected() { return this.epoch !== null; }
    async connect() {
      if (this.connected) return this;
      if (this.pending) return this.pending;
      const pending = send('connect', { id: this.device.id }).then(epoch => {
        if (this.pending !== pending) throw exception('AbortError', 'Connection cancelled.');
        this.epoch = epoch;
        return this;
      });
      this.pending = pending;
      try { return await pending; }
      finally { if (this.pending === pending) this.pending = null; }
    }
    disconnected() {
      const wasConnected = this.connected;
      this.epoch = this.pending = null;
      this.services.clear();
      if (wasConnected) this.device.dispatchEvent(new Event('gattserverdisconnected'));
    }
    disconnect() {
      if (!this.connected && !this.pending) return;
      void send('disconnect', { id: this.device.id }).catch(() => {});
      this.disconnected();
    }
    async getPrimaryService(input) {
      const service = serviceID(input);
      const epoch = this.epoch;
      requireConnection(this, epoch);
      if (!this.services.has(service)) {
        await send('service', { id: this.device.id, epoch, service });
        requireConnection(this, epoch);
        if (!this.services.has(service)) this.services.set(service, new BluetoothRemoteGATTService(this, service));
      }
      return this.services.get(service);
    }
  }

  class BluetoothDevice extends EventTarget {
    constructor({ id, name }) {
      super();
      this.id = id;
      this.name = name;
      this.gatt = new BluetoothRemoteGATTServer(this);
    }
  }

  function filterForNative(filter) {
    if (!filter || Object.keys(filter).some(key => !['services', 'name', 'namePrefix', 'manufacturerData'].includes(key))) {
      throw new TypeError('Unsupported Bluetooth filter');
    }
    const native = {};
    if ('services' in filter) native.services = filter.services.map(serviceID);
    if ('name' in filter) native.name = filter.name;
    if ('namePrefix' in filter) native.namePrefix = filter.namePrefix;
    if ('manufacturerData' in filter) {
      const entries = filter.manufacturerData;
      if (entries.length !== 1 || Object.keys(entries[0]).some(key => key !== 'companyIdentifier')
          || !Number.isInteger(entries[0].companyIdentifier)) throw new TypeError('Expected a single company identifier');
      native.company = entries[0].companyIdentifier;
    }
    return native;
  }

  function granted(choice) {
    if (!devices.has(choice.id)) devices.set(choice.id, new BluetoothDevice(choice));
    return devices.get(choice.id);
  }

  const bluetooth = {
    async requestDevice(options) {
      if (navigator.userActivation && !navigator.userActivation.isActive) {
        throw exception('SecurityError', 'Choose a device from a tap in the ride.');
      }
      if (!Array.isArray(options?.filters) || !options.filters.length || options.acceptAllDevices || options.exclusionFilters) {
        throw new TypeError('Provide at least one supported Bluetooth filter');
      }
      const filters = options.filters.map(filterForNative);
      const optionalServices = (options.optionalServices || []).map(serviceID);
      return granted(await send('requestDevice', { filters, optionalServices }));
    }
  };
  // Only the copy of Viro inside the app gets back what the rider paired before. A page from a server asks again.
  if (scheme === 'viro:') bluetooth.getDevices = async () => (await send('getDevices')).map(granted);
  Object.defineProperty(navigator, 'bluetooth', { value: bluetooth });

  // Main-frame native callbacks carry both a document token and a connection generation.
  Object.defineProperty(window, '__rideBluetoothEvent', { value(token, message) {
    if (!trusted() || token !== session) return;
    const server = devices.get(message.id)?.gatt;
    if (!server || !server.connected || server.epoch !== message.epoch) return;
    if (message.type === 'disconnected') return server.disconnected();
    if (message.type !== 'value') return;
    const service = server.services.get(serviceID(message.service));
    const characteristic = service?.characteristics.get(characteristicID(message.characteristic));
    if (!characteristic) return;
    characteristic.value = view(message.data);
    characteristic.dispatchEvent(new Event('characteristicvaluechanged'));
  }});

  // Match the existing ride and remote screens without holding the display awake on home.
  document.addEventListener('DOMContentLoaded', () => {
    let previous = 'home';
    function syncScreen() {
      const mode = document.body.classList.contains('riding') ? 'ride'
        : document.querySelector('#main > .remote') ? 'remote' : 'home';
      if (mode === previous) return;
      previous = mode;
      void send('screen', { mode }).catch(() => { previous = null; });
    }
    const screenObserver = new MutationObserver(syncScreen);
    screenObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    const main = document.getElementById('main');
    if (main) screenObserver.observe(main, { childList: true });
    document.addEventListener('visibilitychange', syncScreen);
    syncScreen();
  }, { once: true });

  // Ride exports use detached anchors and may revoke their object URL immediately after click().
  // Keep the local Blob for the duration of the read. Never follow a redirect to obtain a ride file.
  const localBlobs = new Map();
  const createURL = URL.createObjectURL.bind(URL);
  const revokeURL = URL.revokeObjectURL.bind(URL);
  URL.createObjectURL = blob => {
    const url = createURL(blob);
    if (blob instanceof Blob && new URL(url).origin === trustedOrigin) localBlobs.set(url, blob);
    return url;
  };
  URL.revokeObjectURL = url => { localBlobs.delete(String(url)); revokeURL(url); };
  const sizeLimit = 16 * 1024 * 1024;
  let exporting = false;
  async function share(source, name) {
    if (exporting) return;
    exporting = true;
    try {
      const url = new URL(source);
      if (url.origin !== trustedOrigin || url.username || url.password) throw new Error();
      let blob = localBlobs.get(source);
      if (!blob && url.protocol === 'https:') {
        const response = await fetch(source, { mode: 'same-origin', redirect: 'error', credentials: 'same-origin' });
        if (!response.ok || Number(response.headers.get('content-length')) > sizeLimit) throw new Error();
        blob = await response.blob();
      }
      if (!blob || blob.size > sizeLimit) throw new Error();
      const data = encode(new Uint8Array(await blob.arrayBuffer()));
      await send('share', { name, source, data });
    } catch {
      await send('shareFailed').catch(() => {});
    } finally {
      exporting = false;
    }
  }
  function intercept(anchor) {
    if (!trusted() || anchor?.ownerDocument !== document || !/\.(fit|tcx|zwo)$/i.test(anchor.download)) return false;
    void share(anchor.href, anchor.download);
    return true;
  }
  const click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function() {
    if (!intercept(this)) return click.call(this);
  };
  document.addEventListener('click', event => {
    const anchor = event.target.closest?.('a[download]');
    if (intercept(anchor)) event.preventDefault();
  }, true);
})
