import UIKit
import CoreBluetooth

typealias BridgeReply = @MainActor (Any?, String?) -> Void
typealias BridgeMessage = [String: Any]

/// Entirely page-scoped. A device ID is an opaque grant, not a CoreBluetooth identifier.
@MainActor
final class BluetoothHub: NSObject, @preconcurrency CBCentralManagerDelegate {
    var isTrusted: () -> Bool = { false }
    var sendEvent: (BridgeMessage) -> Void = { _ in }
    private var manager: CBCentralManager?
    private var links: [UUID: DeviceLink] = [:]
    private var picker: DevicePicker?
    private var request: DeviceRequest?
    private var selection: BridgeReply?
    private var scanTimer: Timer?

    func handle(_ command: String, _ body: BridgeMessage, site: TrustedSite,
                presenter: UIViewController, reply: @escaping BridgeReply) {
        guard isTrusted() else { return reply(nil, "SecurityError|Ride is inactive.") }
        if command == "requestDevice" {
            guard let query = DeviceRequest(body) else {
                return reply(nil, "NotSupportedError|Use a supported cycling service or device name filter.")
            }
            guard picker == nil, presenter.presentedViewController == nil else {
                return reply(nil, "InvalidStateError|Another dialog is open.")
            }
            let chooser = DevicePicker(site: site.origin, request: query)
            picker = chooser
            request = query
            selection = reply
            chooser.onScan = { [weak self] in self?.beginScan() }
            chooser.onClose = { [weak self] choice in self?.finish(choice) }
            let sheet = UINavigationController(rootViewController: chooser)
            sheet.isModalInPresentation = true
            sheet.sheetPresentationController?.detents = [.medium(), .large()]
            sheet.sheetPresentationController?.prefersGrabberVisible = true
            presenter.present(sheet, animated: true)
            expireScan(after: 90)
            return
        }
        guard let id = body["id"] as? String, let link = links.values.first(where: { $0.id == id }) else {
            return reply(nil, "SecurityError|Pair this device first.")
        }
        link.handle(command, body, reply: reply)
    }

    private func beginScan() {
        guard isTrusted(), picker != nil else { return finish(nil) }
        expireScan(after: 45)
        if let manager {
            centralManagerDidUpdateState(manager)
        } else {
            manager = CBCentralManager(delegate: self, queue: .main, options: [
                CBCentralManagerOptionShowPowerAlertKey: false
            ])
        }
    }

    private func expireScan(after seconds: Double) {
        scanTimer?.invalidate()
        scanTimer = Timer.scheduledTimer(withTimeInterval: seconds, repeats: false) { [weak self] _ in
            MainActor.assumeIsolated { self?.finish(nil, error: "NotFoundError|Device selection timed out.") }
        }
    }

    private func finish(_ choice: DevicePicker.Choice?, error: String = "NotFoundError|Pairing cancelled.") {
        guard let reply = selection, let query = request else { return }
        scanTimer?.invalidate()
        scanTimer = nil
        if manager?.isScanning == true { manager?.stopScan() }
        picker?.navigationController?.dismiss(animated: true)
        picker = nil
        selection = nil
        request = nil
        guard let choice, isTrusted(), manager?.state == .poweredOn else { return reply(nil, error) }
        let key = choice.peripheral.identifier
        guard links[key] != nil || links.count < 12 else {
            return reply(nil, "QuotaExceededError|Reload the ride before pairing another device.")
        }
        let link = links[key] ?? DeviceLink(choice: choice, hub: self)
        link.granted.formUnion(query.services)
        links[key] = link
        reply(["id": link.id, "name": link.name], nil)
    }

    var poweredOn: Bool { manager?.state == .poweredOn }

    func connect(_ peripheral: CBPeripheral) { manager?.connect(peripheral) }

    func cancel(_ peripheral: CBPeripheral) {
        if manager?.state == .poweredOn, peripheral.state != .disconnected {
            manager?.cancelPeripheralConnection(peripheral)
        }
    }

    func disconnectAll(revoke: Bool) {
        finish(nil)
        for link in links.values { link.close("Ride interrupted.") }
        if revoke {
            links.removeAll()
            manager?.delegate = nil
            manager = nil
        }
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        guard central === manager else { return }
        if central.state != .poweredOn {
            for link in links.values { link.close("Bluetooth is unavailable.", cancel: false) }
        }
        guard let picker, picker.scanning else { return }
        switch central.state {
        case .poweredOn:
            guard isTrusted() else { return }
            picker.update("Scanning… Select a device, then tap Pair.")
            central.scanForPeripherals(withServices: nil)
        case .poweredOff: picker.update("Bluetooth is off. Turn it on in Settings, then return here.")
        case .unauthorized: picker.update("Allow Bluetooth for this app in Settings, then try again.")
        case .unsupported: picker.update("Bluetooth Low Energy is unavailable on this device.")
        default: picker.update("Waiting for Bluetooth…")
        }
    }

    func resumeIfNeeded() {
        guard let manager, picker != nil, manager.state == .poweredOn, !manager.isScanning else { return }
        centralManagerDidUpdateState(manager)
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData advertisement: [String: Any], rssi RSSI: NSNumber) {
        guard central === manager, central.isScanning, isTrusted(), let picker, let request,
              (advertisement[CBAdvertisementDataIsConnectable] as? Bool) != false else { return }
        let localName = (advertisement[CBAdvertisementDataLocalNameKey] as? String) ?? peripheral.name ?? ""
        var services = Set(advertisement[CBAdvertisementDataServiceUUIDsKey] as? [CBUUID] ?? [])
        services.formUnion(advertisement[CBAdvertisementDataOverflowServiceUUIDsKey] as? [CBUUID] ?? [])
        var company: Int?
        if let data = advertisement[CBAdvertisementDataManufacturerDataKey] as? Data, data.count >= 2 {
            company = Int(data[0]) | Int(data[1]) << 8
        }
        guard request.matches(name: localName, services: services, company: company) else { return }
        let label = localName.isEmpty ? "Unnamed device" : localName
        let detail = RSSI.intValue == 127 ? "Bluetooth Low Energy" : "Signal \(RSSI.intValue) dBm"
        picker.add(.init(peripheral: peripheral, name: label, detail: detail))
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        guard central === manager, let link = links[peripheral.identifier] else {
            central.cancelPeripheralConnection(peripheral)
            return
        }
        guard isTrusted() else { return link.close("Ride is inactive.") }
        link.didConnect()
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        guard central === manager else { return }
        links[peripheral.identifier]?.didDisconnect("Could not connect to the device.")
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        guard central === manager else { return }
        links[peripheral.identifier]?.didDisconnect("Device disconnected.")
    }
}
