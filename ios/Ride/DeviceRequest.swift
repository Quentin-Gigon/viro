import CoreBluetooth
import Foundation

/// Convert the bridge's canonical UUIDs to the shortest CoreBluetooth representation.
/// CBUUID(string:) can raise an Objective-C exception on malformed input. Validate first.
func bluetoothID(_ value: Any?) -> CBUUID? {
    guard let string = value as? String, string.utf8.count == 36, UUID(uuidString: string) != nil else { return nil }
    let lower = string.lowercased()
    if lower.hasPrefix("0000"), lower.hasSuffix("-0000-1000-8000-00805f9b34fb") {
        return CBUUID(string: String(lower.dropFirst(4).prefix(4)))
    }
    return CBUUID(string: lower)
}

enum RideProfile {
    static let fitnessMachine = CBUUID(string: "1826")
    static let controlPoint = CBUUID(string: "2AD9")
    static let ride = CBUUID(string: "FC82")
    static let legacyRide = CBUUID(string: "00000001-19CA-4651-86E5-FA29DCDD09D1")
    static let openBike = CBUUID(string: "D273F680-D548-419D-B9D1-FA0472345229")
    static let services: Set<CBUUID> = [
        fitnessMachine, CBUUID(string: "1818"), CBUUID(string: "180D"), CBUUID(string: "1816"),
        CBUUID(string: "180A"), CBUUID(string: "180F"), ride, legacyRide, openBike
    ]

    static func canWrite(_ characteristic: CBUUID, in service: CBUUID) -> Bool {
        switch service {
        case fitnessMachine: return characteristic == controlPoint
        case ride, legacyRide: return characteristic.uuidString == "00000003-19CA-4651-86E5-FA29DCDD09D1"
        case openBike: return ["D273F682-D548-419D-B9D1-FA0472345229",
                               "D273F683-D548-419D-B9D1-FA0472345229"].contains(characteristic.uuidString)
        default: return false
        }
    }
}

/// Zwift Ride bars are two devices with one name. The left one passes on the buttons of both, so that is the one to
/// pair. Each tells its side in the manufacturer data: Zwift's company number, then 8 for left or 7 for right.
enum RideSide: UInt8 {
    case right = 7, left = 8

    init?(manufacturerData data: Data) {
        let bytes = [UInt8](data)
        guard bytes.count >= 3, bytes[0] == 0x4A, bytes[1] == 0x09 else { return nil }
        self.init(rawValue: bytes[2])
    }

    func title(_ name: String) -> String {
        name + (self == .left ? " · Left (choose this one)" : " · Right")
    }

    var advice: String? {
        self == .left ? nil : "Its buttons work through the left one"
    }
}

struct DeviceRequest {
    struct Filter {
        let services: Set<CBUUID>
        let prefix: String?
        let name: String?
        let company: Int?

        init?(_ input: [String: Any]) {
            guard Set(input.keys).isSubset(of: ["services", "namePrefix", "name", "company"]),
                  let identifiers = DeviceRequest.serviceSet(input["services"]),
                  input["services"] == nil || !identifiers.isEmpty else { return nil }
            services = identifiers
            prefix = input["namePrefix"] as? String
            name = input["name"] as? String
            company = input["company"] as? Int
            guard input["namePrefix"] == nil || (1...248).contains(prefix?.utf8.count ?? 0),
                  input["name"] == nil || (1...248).contains(name?.utf8.count ?? 0),
                  input["company"] == nil || (0...65535).contains(company ?? -1),
                  prefix != nil || name != nil || company != nil || !services.isEmpty else { return nil }
        }

        func matches(name candidate: String, services offered: Set<CBUUID>, company identifier: Int?) -> Bool {
            services.isSubset(of: offered)
                && (prefix.map { candidate.hasPrefix($0) } ?? true)
                && (name == nil || name == candidate)
                && (company == nil || company == identifier)
        }
    }

    let filters: [Filter]
    let services: Set<CBUUID>

    init?(_ input: [String: Any]) {
        guard let raw = input["filters"] as? [[String: Any]], (1...16).contains(raw.count),
              let optional = Self.serviceSet(input["optionalServices"]) else { return nil }
        filters = raw.compactMap(Filter.init)
        guard filters.count == raw.count else { return nil }
        services = filters.reduce(into: optional) { $0.formUnion($1.services) }
    }

    private static func serviceSet(_ input: Any?) -> Set<CBUUID>? {
        guard let input else { return [] }
        guard let raw = input as? [String], raw.count <= 16 else { return nil }
        let parsed = raw.compactMap(bluetoothID)
        guard parsed.count == raw.count, Set(parsed).isSubset(of: RideProfile.services) else { return nil }
        return Set(parsed)
    }

    func matches(name: String, services: Set<CBUUID>, company: Int?) -> Bool {
        filters.contains { $0.matches(name: name, services: services, company: company) }
    }

    var permissionText: String {
        var labels = [String]()
        if services.contains(RideProfile.fitnessMachine) { labels.append("control trainer resistance") }
        if !services.isDisjoint(with: [RideProfile.ride, RideProfile.legacyRide, RideProfile.openBike]) {
            labels.append("use handlebar controls")
        }
        if services.contains(CBUUID(string: "180D")) { labels.append("read heart rate") }
        if services.contains(CBUUID(string: "1818")) { labels.append("read power") }
        if services.contains(CBUUID(string: "1816")) { labels.append("read speed and cadence") }
        if labels.isEmpty { return "Pairing lets this ride connect to the device you select." }
        return "Pairing lets this ride " + ListFormatter.localizedString(byJoining: labels) + "."
    }
}

/// A device the rider paired in the copy of Viro inside the app.
struct PairedDevice: Codable, Equatable {
    let id: String        // the random ID the page knows it by
    let peripheral: UUID  // what CoreBluetooth calls it on this device. The page never sees this.
    let name: String
    let services: [String]

    var granted: Set<CBUUID> { RideProfile.services.filter { services.contains($0.uuidString) } }
}

/// The app's own pages get these back after a reload or a restart, so the rider chooses each device once.
/// Pages from a server never do: there a grant ends with the page.
enum PairedDevices {
    static let key = "pairedDevices"
    static let limit = 8

    static func load(from store: UserDefaults = .standard) -> [PairedDevice] {
        store.data(forKey: key).flatMap { try? JSONDecoder().decode([PairedDevice].self, from: $0) } ?? []
    }

    /// Remember a choice. The newest comes first, and the oldest make way.
    static func add(_ peripheral: UUID, name: String, services: Set<CBUUID>,
                    to store: UserDefaults = .standard) -> PairedDevice {
        var list = load(from: store)
        let before = list.first { $0.peripheral == peripheral }
        list.removeAll { $0.peripheral == peripheral }
        let device = PairedDevice(id: before?.id ?? UUID().uuidString, peripheral: peripheral, name: name,
                                  services: services.union(before?.granted ?? []).map(\.uuidString).sorted())
        list.insert(device, at: 0)
        store.set(try? JSONEncoder().encode(Array(list.prefix(limit))), forKey: key)
        return device
    }
}
