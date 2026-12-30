import CoreBluetooth
import Foundation

/// One queue per selected peripheral. Every response must match the active operation
/// and the exact characteristic instance for this connection.
@MainActor
final class DeviceLink: NSObject, @preconcurrency CBPeripheralDelegate {
    private struct Job {
        let command: String
        let service: CBUUID
        let characteristic: CBUUID?
        let data: Data?
        let reply: BridgeReply
    }

    let id: String
    let name: String
    var granted: Set<CBUUID> = []
    private let peripheral: CBPeripheral
    private weak var hub: BluetoothHub?
    private var epoch: String?
    private var connecting: BridgeReply?
    private var disconnecting = false
    private var timeout: Timer?
    private var queue: [Job] = []
    private var current: Job?
    private var target: CBCharacteristic?
    private var services: [CBUUID: CBService] = [:]
    private var characteristics: [CBUUID: [CBUUID: CBCharacteristic]] = [:]

    init(id: String, peripheral: CBPeripheral, name: String, hub: BluetoothHub) {
        self.id = id
        self.peripheral = peripheral
        self.name = name
        self.hub = hub
        super.init()
        peripheral.delegate = self
    }

    func handle(_ command: String, _ body: BridgeMessage, reply: @escaping BridgeReply) {
        if command == "disconnect" {
            close("Device disconnected.")
            return reply(nil, nil)
        }
        if command == "connect" {
            if let epoch, peripheral.state == .connected { return reply(epoch, nil) }
            guard hub?.poweredOn == true else { return reply(nil, "NetworkError|Bluetooth is off.") }
            guard connecting == nil, disconnecting || peripheral.state == .disconnected else {
                return reply(nil, "NetworkError|Wait for the previous connection to finish.")
            }
            connecting = reply
            startTimeout()
            // gatt.disconnect() is synchronous in JS. CoreBluetooth's disconnect is asynchronous.
            if !disconnecting { hub?.connect(peripheral) }
            return
        }
        guard let epoch, body["epoch"] as? String == epoch, peripheral.state == .connected else {
            return reply(nil, "NetworkError|Reconnect before using this service.")
        }
        guard let service = bluetoothID(body["service"]), granted.contains(service) else {
            return reply(nil, "SecurityError|This service was not requested when pairing.")
        }
        guard queue.count < 24 else { return reply(nil, "InvalidStateError|Too many pending operations.") }
        var data: Data?
        if command == "write" || command == "writeNoResponse" {
            guard let encoded = body["data"] as? String, encoded.utf8.count <= 684,
                  let bytes = Data(base64Encoded: encoded), (1...512).contains(bytes.count) else {
                return reply(nil, "InvalidModificationError|Invalid Bluetooth payload.")
            }
            data = bytes
        }
        queue.append(Job(command: command, service: service, characteristic: bluetoothID(body["characteristic"]),
                         data: data, reply: reply))
        process()
    }

    func didConnect() {
        if disconnecting { hub?.cancel(peripheral); return }
        guard let reply = connecting else { return close("Connection cancelled.") }
        timeout?.invalidate()
        connecting = nil
        let token = UUID().uuidString
        epoch = token
        reply(token, nil)
    }

    func didDisconnect(_ reason: String) {
        if disconnecting, connecting != nil, hub?.isTrusted() == true, hub?.poweredOn == true {
            disconnecting = false
            hub?.connect(peripheral)
        } else {
            close(reason, cancel: false)
        }
    }

    private func startTimeout() {
        timeout?.invalidate()
        timeout = Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { [weak self] _ in
            // A late callback must never resolve another request. End the entire connection.
            MainActor.assumeIsolated { self?.close("Bluetooth operation timed out.") }
        }
    }

    func close(_ reason: String, cancel: Bool = true) {
        timeout?.invalidate()
        timeout = nil
        let oldEpoch = epoch
        epoch = nil
        services.removeAll()
        characteristics.removeAll()
        let error = "NetworkError|" + reason
        connecting?(nil, error)
        connecting = nil
        current?.reply(nil, error)
        current = nil
        target = nil
        for job in queue { job.reply(nil, error) }
        queue.removeAll()
        if cancel, peripheral.state != .disconnected, hub?.poweredOn == true {
            disconnecting = true
            hub?.cancel(peripheral)
        } else {
            disconnecting = false
        }
        if let oldEpoch {
            hub?.sendEvent(["type": "disconnected", "id": id, "epoch": oldEpoch])
        }
    }

    private func finish(_ result: Any? = nil, error: String? = nil) {
        guard let job = current else { return }
        timeout?.invalidate()
        current = nil
        target = nil
        job.reply(result, error)
        process()
    }

    private func process() {
        guard current == nil, !queue.isEmpty else { return }
        guard hub?.isTrusted() == true, peripheral.state == .connected else {
            return close("Ride is inactive.")
        }
        let job = queue.removeFirst()
        current = job
        startTimeout()
        if job.command == "service" {
            if services[job.service] != nil { return finish() }
            return peripheral.discoverServices([job.service])
        }
        guard let service = services[job.service], let cid = job.characteristic else {
            return finish(error: "NotFoundError|Discover the service first.")
        }
        if job.command == "characteristic" {
            if characteristics[job.service]?[cid] != nil { return finish() }
            return peripheral.discoverCharacteristics([cid], for: service)
        }
        guard let characteristic = characteristics[job.service]?[cid] else {
            return finish(error: "NotFoundError|Discover the characteristic first.")
        }
        target = characteristic
        let properties = characteristic.properties
        switch job.command {
        case "start", "stop":
            guard !properties.intersection([.notify, .indicate, .notifyEncryptionRequired,
                                              .indicateEncryptionRequired]).isEmpty else {
                return finish(error: "NotSupportedError|Notifications are unavailable.")
            }
            let enable = job.command == "start"
            if characteristic.isNotifying == enable { return finish() }
            peripheral.setNotifyValue(enable, for: characteristic)
        case "read":
            guard properties.contains(.read) else { return finish(error: "NotSupportedError|Cannot read this value.") }
            peripheral.readValue(for: characteristic)
        case "write", "writeNoResponse":
            let withResponse = job.command == "write"
            let type: CBCharacteristicWriteType = withResponse ? .withResponse : .withoutResponse
            guard granted.contains(job.service), RideProfile.canWrite(cid, in: job.service) else {
                return finish(error: "SecurityError|Writes are limited to paired trainer and handlebar controls.")
            }
            guard properties.contains(withResponse ? .write : .writeWithoutResponse) else {
                return finish(error: "NotSupportedError|Write mode unavailable.")
            }
            guard let bytes = job.data, bytes.count <= peripheral.maximumWriteValueLength(for: type) else {
                return finish(error: "InvalidModificationError|Payload exceeds the device limit.")
            }
            if withResponse {
                peripheral.writeValue(bytes, for: characteristic, type: .withResponse)
            } else {
                sendWhenReady()
            }
        default: finish(error: "NotSupportedError|Unknown operation.")
        }
    }

    private func sendWhenReady() {
        guard current?.command == "writeNoResponse", let characteristic = target, let data = current?.data,
              peripheral.canSendWriteWithoutResponse else { return }
        guard hub?.isTrusted() == true, peripheral.state == .connected else { return close("Ride is inactive.") }
        peripheral.writeValue(data, for: characteristic, type: .withoutResponse)
        finish()
    }

    func peripheralIsReady(toSendWriteWithoutResponse peripheral: CBPeripheral) { sendWhenReady() }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard let job = current, job.command == "service" else { return }
        guard error == nil, let service = peripheral.services?.first(where: {
            $0.uuid == job.service && $0.isPrimary
        }) else { return finish(error: "NotFoundError|Service unavailable.") }
        services[job.service] = service
        finish()
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        guard let job = current, job.command == "characteristic", services[job.service] === service else { return }
        guard error == nil, let cid = job.characteristic,
              let characteristic = service.characteristics?.first(where: { $0.uuid == cid }) else {
            return finish(error: "NotFoundError|Characteristic unavailable.")
        }
        characteristics[job.service, default: [:]][cid] = characteristic
        finish()
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateNotificationStateFor characteristic: CBCharacteristic,
                    error: Error?) {
        guard let job = current, job.command == "start" || job.command == "stop", target === characteristic else { return }
        guard error == nil, characteristic.isNotifying == (job.command == "start") else {
            return finish(error: "NetworkError|Could not change notifications.")
        }
        finish()
    }

    func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic, error: Error?) {
        guard current?.command == "write", target === characteristic else { return }
        finish(error: error == nil ? nil : "NetworkError|Device rejected the write.")
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        let reading = current?.command == "read" && target === characteristic
        guard error == nil, let value = characteristic.value else {
            if reading { finish(error: "NetworkError|Cannot read the device value.") }
            return
        }
        let encoded = value.base64EncodedString()
        if reading { finish(encoded) }
        guard let epoch, characteristic.isNotifying, let service = characteristic.service,
              characteristics[service.uuid]?[characteristic.uuid] === characteristic,
              granted.contains(service.uuid), hub?.isTrusted() == true else { return }
        hub?.sendEvent(["type": "value", "id": id, "epoch": epoch, "service": service.uuid.uuidString,
                        "characteristic": characteristic.uuid.uuidString, "data": encoded])
    }

    func peripheral(_ peripheral: CBPeripheral, didModifyServices invalidatedServices: [CBService]) {
        if invalidatedServices.contains(where: { services[$0.uuid] === $0 }) {
            close("Bluetooth services changed.")
        }
    }
}
