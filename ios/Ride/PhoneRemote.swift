import Foundation
import Network

/// The ride on screen, or the home screen before one, and the buttons a phone has pressed for it. The same
/// rules as `Live` in `bridge/server.py`. Nothing here is saved.
final class LiveRide {
    /// What a phone may ask for in each phase. The rider's screen decides: it knows if the trainer is safe.
    private static let presses: [String: Set<String>] = [
        "home": ["start", "workout", "course", "mode"],
        "active": ["up", "down", "ease", "erg", "skip", "pause", "finish", "camera", "focus", "audio"],
        "waiting": ["finish", "camera", "focus", "audio"],
        "paused": ["resume", "finish"],
    ]
    /// These come with the id of what was picked.
    private static let picks: Set<String> = ["workout", "course", "mode"]
    private var value: [String: Any]?
    private var key: String?
    private var last: TimeInterval = 0
    private var counter = 0
    private var commands: [(n: Int, action: String, pick: String?, time: TimeInterval)] = []
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }
    private var id: String? { value?["id"] as? String }

    private func clear() {
        value = nil
        key = nil
        commands.removeAll()
    }

    /// Who gets the phone: a trainer ride, then a preview, then a home screen with a trainer, then one without.
    private static func rank(_ value: [String: Any]) -> Int {
        if value["phase"] as? String == "home" { return value["ready"] as? Bool == true ? 1 : 0 }
        return value["demo"] as? Bool == true ? 2 : 3
    }

    /// The ride or preview that is open, or nil. Only the phone asks for the home screen as well: everything else
    /// takes an answer here to mean that somebody is riding.
    func read(home: Bool = false) -> [String: Any]? {
        guard let value, now - last <= 9, home || value["phase"] as? String != "home" else { return nil }
        return value
    }

    /// Finishing a ride ends its live screen, even if the rider's own close packet went missing.
    func recorded(_ ride: String?) { if let ride, ride == id { clear() } }

    /// The rider's screen reports in, and collects the presses it has not handled yet.
    func pulse(_ data: [String: Any]) throws -> [String: Any] {
        if data["close"] as? Bool == true {
            if let key, data["key"] as? String == key { clear() }
            return [:]
        }
        guard let next = data["value"] as? [String: Any], let ride = next["id"] as? String,
              next["demo"] is Bool, let phase = next["phase"] as? String,
              Self.presses[phase] != nil,
              let size = try? JSONSerialization.data(withJSONObject: next).count, size < (phase == "home" ? 7000 : 2800) else {
            throw RideStore.Failure.invalid("Invalid live screen")
        }
        let open = read(home: true)
        if open == nil || data["key"] as? String != key || id != ride {
            if let open, Self.rank(next) <= Self.rank(open) {
                // A preview in a second window must not hijack an ongoing trainer ride.
                return ["busy": true, "commands": [Any]()]
            }
            key = UUID().uuidString
            commands.removeAll()
        }
        let ack = (data["ack"] as? NSNumber)?.intValue ?? 0
        last = now
        value = next
        commands.removeAll { $0.n <= ack || last - $0.time >= 4 }
        return ["key": key ?? "", "commands": commands.map { command in
            var packet: [String: Any] = ["n": command.n, "action": command.action]
            packet["pick"] = command.pick
            return packet
        }]
    }

    func press(_ data: [String: Any]) throws {
        guard let live = read(home: true), let ride = data["id"] as? String, ride == id else {
            throw RideStore.Failure.invalid("Ride ended")
        }
        guard let phase = live["phase"] as? String, let action = data["action"] as? String,
              Self.presses[phase]?.contains(action) == true else {
            throw RideStore.Failure.invalid("Not possible right now")
        }
        var pick: String?
        if Self.picks.contains(action) {
            pick = data["pick"] as? String
            guard pick?.range(of: #"\A[A-Za-z0-9_-]{1,80}\z"#, options: .regularExpression) != nil else {
                throw RideStore.Failure.invalid("Invalid choice")
            }
        }
        // These end whatever came before them. A shift must not follow a pause.
        if ["pause", "resume", "finish"].contains(action) { commands.removeAll() }
        guard commands.count < 4 else { throw RideStore.Failure.invalid("Wait for the rider screen") }
        counter += 1
        commands.append((counter, action, pick, now))
    }
}

/// Answers a phone on the same Wi-Fi, so it can start, follow and steer a ride without any server.
///
/// It listens only after the rider opens Phone remote. A phone gets the remote's own page and
/// nothing else of the app: no ride history, settings or Bluetooth. The workouts and courses to choose from,
/// the live numbers and the buttons need the random key in the QR code, which is new each time the app starts.
/// Main queue only.
final class PhoneRemote {
    static let shared = PhoneRemote()
    /// Everything remote.html loads. Fonts and the Home Screen icon come on top.
    private static let pages: Set<String> = [
        "/remote.html", "/remote-page.mjs", "/remote.mjs", "/ui.mjs", "/data.mjs", "/workouts.mjs",
        "/actions.mjs", "/bluetooth.mjs", "/zwift.mjs",
        "/style.css", "/ride.css", "/mark.svg", "/art/icon-192.png",
    ]
    private static let policy = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        + "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    private static let maxRequest = 16_384

    let live = LiveRide()
    /// Reads one of the pages inside the app. Set by `LocalSite`.
    var page: ((String) -> (String, Data)?)?
    private let key = (0..<20).map { _ in String(format: "%02x", UInt8.random(in: 0...255)) }.joined()
    private var listener: NWListener?
    private var port: NWEndpoint.Port?
    private var ready = false
    private var problem: String?
    private var seen: TimeInterval = -60
    private var connections: [ObjectIdentifier: NWConnection] = [:]

    /// Start listening if needed, and say where a phone finds the ride.
    func open() -> [String: Any] {
        if listener == nil { listen() }
        var state: [String: Any] = ["url": NSNull(), "phone": ProcessInfo.processInfo.systemUptime - seen < 4]
        if let problem { state["error"] = problem }
        guard ready, let port else { return state }
        if let address = Self.address() {
            state["url"] = "http://\(address):\(port.rawValue)/#\(key)"
        } else {
            state["error"] = "Connect this device to Wi-Fi first."
        }
        return state
    }

    func close() {
        listener?.stateUpdateHandler = nil
        listener?.cancel()
        listener = nil
        ready = false
        connections.values.forEach { $0.cancel() }
        connections.removeAll()
    }

    private func listen() {
        let parameters = NWParameters.tcp
        parameters.allowLocalEndpointReuse = true
        parameters.prohibitedInterfaceTypes = [.cellular]
        // Keep the port when listening again, so a phone that is already connected finds its way back.
        guard let made = try? NWListener(using: parameters, on: port ?? .any) else {
            port = nil
            problem = "This device could not start the phone remote."
            return
        }
        listener = made
        made.newConnectionHandler = { [weak self] in self?.accept($0) }
        made.stateUpdateHandler = { [weak self, weak made] state in
            guard let self, let made, self.listener === made else { return }
            switch state {
            case .ready:
                self.port = made.port
                self.ready = true
                self.problem = nil
            case .failed:
                self.close()
                self.port = nil
                self.problem = "This device could not start the phone remote."
            default: break
            }
        }
        made.start(queue: .main)
    }

    /// This device's address on the local network: Wi-Fi or a cable, never a VPN or mobile data.
    static func address() -> String? {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { return nil }
        defer { freeifaddrs(list) }
        var found: [(Int, String)] = []
        for item in sequence(first: list, next: { $0?.pointee.ifa_next }) {
            guard let entry = item?.pointee, let raw = entry.ifa_addr, raw.pointee.sa_family == UInt8(AF_INET),
                  entry.ifa_flags & UInt32(IFF_UP | IFF_RUNNING) == UInt32(IFF_UP | IFF_RUNNING) else { continue }
            let name = String(cString: entry.ifa_name)
            guard name.hasPrefix("en"), let number = Int(name.dropFirst(2)) else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(raw, socklen_t(raw.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0
            else { continue }
            let address = String(cString: host)
            if !address.hasPrefix("169.254.") { found.append((number, address)) }
        }
        return found.min { $0.0 < $1.0 }?.1
    }

    // MARK: One small HTTP request per connection

    private func accept(_ connection: NWConnection) {
        guard connections.count < 32 else { return connection.cancel() }
        let id = ObjectIdentifier(connection)
        connections[id] = connection
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            switch state {
            case .failed: connection?.cancel()
            case .cancelled: self?.connections[id] = nil
            default: break
            }
        }
        connection.start(queue: .main)
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak connection] in connection?.cancel() }
        read(connection, Data())
    }

    private func read(_ connection: NWConnection, _ earlier: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: Self.maxRequest) { [weak self] data, _, done, error in
            guard let self else { return connection.cancel() }
            let all = earlier + (data ?? Data())
            if let (method, path, headers, body) = Self.parse(all) {
                self.send(connection, method, self.answer(method, path, headers, body))
            } else if done || error != nil || all.count > Self.maxRequest {
                connection.cancel()
            } else {
                self.read(connection, all)
            }
        }
    }

    /// The request, or nil while part of it is still on its way.
    static func parse(_ data: Data) -> (String, String, [String: String], Data)? {
        guard let end = data.range(of: Data("\r\n\r\n".utf8)) else { return nil }
        let lines = String(decoding: data[data.startIndex..<end.lowerBound], as: UTF8.self).components(separatedBy: "\r\n")
        let first = lines[0].split(separator: " ")
        guard first.count == 3 else { return ("", "", [:], Data()) }
        var headers: [String: String] = [:]
        for line in lines.dropFirst() {
            guard let colon = line.firstIndex(of: ":") else { continue }
            headers[line[..<colon].lowercased()] = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
        }
        let length = Int(headers["content-length"] ?? "0") ?? -1
        guard length >= 0, length <= maxRequest else { return ("", "", [:], Data()) }
        let body = data[end.upperBound...]
        guard body.count >= length else { return nil }
        let path = first[1].split(separator: "?", omittingEmptySubsequences: false)[0]
        return (String(first[0]), String(path), headers, Data(body.prefix(length)))
    }

    private func answer(_ method: String, _ path: String, _ headers: [String: String], _ body: Data) -> (Int, String, Data) {
        func json(_ status: Int, _ value: Any) -> (Int, String, Data) {
            (status, "application/json", (try? JSONSerialization.data(withJSONObject: value, options: .fragmentsAllowed)) ?? Data())
        }
        if path.hasPrefix("/api/") {
            guard Self.same(headers["x-viro-key"] ?? "", key) else { return json(403, ["error": "Scan the code in Viro again."]) }
            seen = ProcessInfo.processInfo.systemUptime
            switch (method, path) {
            case ("GET", "/api/screen"): return json(200, live.read(home: true) ?? NSNull())
            case ("POST", "/api/press"):
                guard let data = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
                    return json(400, ["error": "Expected JSON object"])
                }
                do { try live.press(data) } catch RideStore.Failure.invalid(let message) {
                    return json(400, ["error": message])
                } catch { return json(400, ["error": "Malformed press"]) }
                return json(200, ["ok": true])
            default: return json(404, ["error": "Not found"])
            }
        }
        guard method == "GET" || method == "HEAD" else { return json(405, ["error": "Not allowed"]) }
        let name = path == "/" ? "/remote.html" : path
        guard Self.pages.contains(name) || (name.hasPrefix("/fonts/") && name.hasSuffix(".woff2")),
              let (mime, data) = page?(name) else { return json(404, ["error": "Not found"]) }
        return (200, mime, data)
    }

    /// Compare without giving away how much of a guess was right.
    private static func same(_ a: String, _ b: String) -> Bool {
        let a = Array(a.utf8), b = Array(b.utf8)
        return a.count == b.count && zip(a, b).reduce(0) { $0 | ($1.0 ^ $1.1) } == 0
    }

    private func send(_ connection: NWConnection, _ method: String, _ reply: (Int, String, Data)) {
        let (status, mime, body) = reply
        let text = mime.hasPrefix("text/") || mime == "application/json"
        let head = [
            "HTTP/1.1 \(status) \(status == 200 ? "OK" : "Error")",
            "Content-Type: \(mime)\(text ? "; charset=utf-8" : "")",
            "Content-Length: \(body.count)",
            "Cache-Control: no-store",
            "Connection: close",
            "X-Content-Type-Options: nosniff",
            "Referrer-Policy: no-referrer",
            "Cross-Origin-Resource-Policy: same-origin",
            "Content-Security-Policy: \(Self.policy)",
        ].joined(separator: "\r\n") + "\r\n\r\n"
        connection.send(content: Data(head.utf8) + (method == "HEAD" ? Data() : body), contentContext: .finalMessage,
                        isComplete: true, completion: .contentProcessed { error in
            // Let the phone read to the end first. The 15-second limit closes one that never does.
            if error != nil { connection.cancel() } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { connection.cancel() }
            }
        })
    }
}
