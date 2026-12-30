import Foundation

/// The ride log of the copy of Viro inside the app. It follows `bridge/store.py` rule for rule, so a
/// ride saved here matches one saved by a Viro server. `tests/test_app_store.py` compares the two.
/// Two files per ride: `<id>.json` holds the summary and `<id>.samples.json` the one-second samples.
final class RideStore {
    enum Failure: Error {
        case invalid(String)   // The server's ValueError: the message goes back to the page.
        case malformed         // The server's KeyError and TypeError: "Malformed ride".
    }

    static let courses = ["zurich", "leman", "bielersee", "buchenegg", "chasseral", "scheidegg", "tremola", "alpine",
                          "lanzarote", "aurora", "custom"]
    static let modes = ["guided", "erg", "terrain", "observe"]
    static let maxSeconds = 12.0 * 3600
    private static let id = try! NSRegularExpression(pattern: #"^[A-Za-z0-9_-]{8,80}\z"#)

    private let folder: URL
    private let now: () -> Date
    private let files = FileManager.default

    init(folder: URL, now: @escaping () -> Date = Date.init) throws {
        self.folder = folder
        self.now = now
        try files.createDirectory(at: folder, withIntermediateDirectories: true,
                                  attributes: [.posixPermissions: 0o700])
    }

    /// Application Support/Viro/rides in the app's own container.
    static func standard() throws -> RideStore {
        let base = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                               appropriateFor: nil, create: true)
        return try RideStore(folder: base.appendingPathComponent("Viro/rides", isDirectory: true))
    }

    // MARK: Checks, as in store.py

    private static func require(_ test: Bool, _ message: String) throws {
        if !test { throw Failure.invalid(message) }
    }

    /// JSON true and false arrive as NSNumber too. The server refuses them as numbers.
    private static func number(_ value: Any?) -> Double? {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID() else { return nil }
        return n.doubleValue
    }

    private static func num(_ value: Any?, _ minimum: Double, _ maximum: Double, _ label: String) throws -> Double {
        guard let v = number(value), v.isFinite, minimum <= v, v <= maximum else {
            throw Failure.invalid("Invalid \(label)")
        }
        return v
    }

    private static func optional(_ value: Any?, _ minimum: Double, _ maximum: Double, _ label: String) throws -> Any {
        if value == nil || value is NSNull { return NSNull() }
        return json(try num(value, minimum, maximum, label))
    }

    /// A required key. A missing one is a malformed ride; a null one fails the check that follows.
    private static func field(_ object: [String: Any], _ key: String) throws -> Any {
        guard let value = object[key] else { throw Failure.malformed }
        return value
    }

    private static func short(_ value: Any?, _ length: Int, _ label: String = "text") throws -> String {
        guard let text = value as? String, text.unicodeScalars.count <= length else {
            throw Failure.invalid("Invalid \(label)")
        }
        return text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
    }

    /// Whole numbers stay whole in the file, as they do in the server's log.
    private static func json(_ value: Double) -> Any {
        value == value.rounded() && abs(value) < 9e15 ? NSNumber(value: Int64(value)) : NSNumber(value: value)
    }

    private static func validID(_ value: Any?) -> String? {
        guard let text = value as? String,
              id.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil else { return nil }
        return text
    }

    // MARK: Numbers shown after the ride

    /// One decimal, rounded from the exact value like Python's round(x, 1) in store.py.
    private static func round1(_ value: Double) -> Double { Double(String(format: "%.1f", value)) ?? value }

    static func metrics(_ samples: [[String: Any]]) -> [String: Any] {
        func average(_ key: String) -> Any {
            let values = samples.compactMap { number($0[key]) }
            return values.isEmpty ? NSNull() : json(round1(values.reduce(0, +) / Double(values.count)))
        }
        let watts = samples.compactMap { number($0["watts"]) }
        // One sample per active second. Reset rolling windows across missing telemetry.
        var segment: [Double] = [], total = 0.0, fourth = 0.0, count = 0
        var last: [String: Any]?
        for sample in samples {
            let w = number(sample["watts"])
            if let last, let t = number(sample["t"]), let at = number(sample["at"]),
               let lastT = number(last["t"]), let lastAt = number(last["at"]),
               t - lastT > 1.6 || at - lastAt > 1800 {
                segment = []; total = 0
            }
            if w == nil { segment = []; total = 0 }
            last = sample
            guard let w else { continue }
            segment.append(w)
            total += w
            if segment.count > 30 { total -= segment.removeFirst() }
            if segment.count == 30 {
                fourth += pow(total / 30, 4)
                count += 1
            }
        }
        var onTarget = 0, targeted = 0
        for sample in samples {
            guard let target = number(sample["target"]), target != 0, let w = number(sample["watts"]) else { continue }
            targeted += 1
            if abs(w - target) <= max(10, 0.1 * target) { onTarget += 1 }
        }
        return [
            "avgPower": average("watts"), "avgHr": average("hr"), "avgRpm": average("rpm"),
            "peakPower": watts.max().map(json) ?? NSNull(),
            "np": count > 0 ? json(pow(fourth / Double(count), 0.25).rounded(.toNearestOrEven)) : NSNull(),
            "onTarget": targeted > 0
                ? json((100 * Double(onTarget) / Double(targeted)).rounded(.toNearestOrEven)) : NSNull(),
            "workKj": json(round1(watts.reduce(0, +) / 1000)),
        ]
    }

    private static func feedback(_ values: [String: Any]) throws -> [String: Any] {
        ["rpe": try optional(values["rpe"], 1, 10, "effort"),
         "note": try short(values["note"] ?? "", 400)]
    }

    // MARK: Files

    private func summaryURL(_ id: String) -> URL { folder.appendingPathComponent(id + ".json") }
    private func samplesURL(_ id: String) -> URL { folder.appendingPathComponent(id + ".samples.json") }

    private func read(_ url: URL) -> Any? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    private func write(_ value: Any, to url: URL) throws {
        let data = try JSONSerialization.data(withJSONObject: value)
        try data.write(to: url, options: .atomic)
        try? files.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
    }

    // MARK: The API the page uses

    func save(_ r: [String: Any]) throws -> [String: Any] {
        typealias S = RideStore
        try S.require(r["source"] as? String == "trainer", "Only trainer rides go to the coach")
        guard let id = S.validID(try S.field(r, "id")) else { throw Failure.invalid("Invalid ride ID") }
        let clock = (now().timeIntervalSince1970 + 300) * 1000
        let start = try S.num(try S.field(r, "startedAt"), 1_609_459_200_000, clock, "ride start")
        let end = try S.num(try S.field(r, "endedAt"), start, min(start + 86_400_000, clock), "ride end")
        let elapsed = try S.num(try S.field(r, "elapsed"), 1, min(S.maxSeconds, (end - start) / 1000 + 3), "active time")
        let distance = try S.num(try S.field(r, "distance"), 0, elapsed * 60 + 50, "distance")
        let mode = try S.field(r, "mode") as? String, route = try S.field(r, "route") as? String
        try S.require(S.modes.contains(mode ?? "") && S.courses.contains(route ?? ""), "Invalid mode or course")
        let raw = try S.field(r, "samples") as? [Any]
        try S.require(raw != nil && 1 <= raw!.count && Double(raw!.count) <= elapsed + 3, "Invalid sample count")

        var points: [[String: Any]] = []
        var blocks = 0, pedalled = false
        var previous: (t: Double, at: Double, distance: Double)?
        for item in raw! {
            guard let s = item as? [String: Any] else { throw Failure.malformed }
            let t = try S.num(try S.field(s, "t"), previous.map { $0.t + 0.05 } ?? 0, elapsed + 1, "sample time")
            let at = try S.num(try S.field(s, "at"), previous?.at ?? start, end + 1000, "timestamp")
            let far = try S.num(try S.field(s, "distance"), previous?.distance ?? 0, distance + 1, "sample distance")
            var point: [String: Any] = [
                "t": S.json(t), "at": S.json(at), "distance": S.json(far),
                "speed": try S.optional(s["speed"], 0, 65, "speed"),
                "altitude": try S.optional(s["altitude"], -500, 9000, "altitude"),
                "hr": try S.optional(s["hr"], 20, 250, "heart rate"),
                "rpm": try S.optional(s["rpm"], 0, 250, "cadence"),
                "watts": try S.optional(s["watts"], 0, 3500, "power"),
                "target": try S.optional(s["target"], 0, 1500, "target"),
            ]
            if let block = s["block"] {
                blocks += 1
                try S.require(blocks <= 500, "Too many workout blocks")
                point["block"] = try S.short(block, 48)
            }
            if (S.number(point["watts"]) ?? 0) > 0 { pedalled = true }
            points.append(point)
            previous = (t, at, far)
        }
        try S.require(pedalled, "No measured pedal power")

        var summary: [String: Any] = [
            "id": id,
            "title": try S.short(try S.field(r, "title"), 100),
            "source": "trainer",
            "mode": mode!, "route": route!,
            "courseName": try S.short(try S.field(r, "courseName"), 100),
            "workoutId": try S.short(r["workoutId"] ?? "", 100),
            "planned": try S.optional(r["planned"], 0, S.maxSeconds, "planned time"),
            "startedAt": S.json(start), "endedAt": S.json(end),
            "elapsed": S.json(elapsed), "distance": S.json(distance),
            "ascent": S.json(try S.num(try S.field(r, "ascent"), 0, 50000, "elevation gain")),
        ]
        summary.merge(S.metrics(points)) { _, new in new }
        summary.merge(try S.feedback(r)) { _, new in new }

        // A ride already in the log stays as it is. The same ID with another start is a clash.
        if let stored = read(summaryURL(id)) as? [String: Any] {
            try S.require(S.number(stored["startedAt"]) == start, "Ride ID already in use")
            return stored
        }
        try write(points, to: samplesURL(id))
        try write(summary, to: summaryURL(id))
        return summary
    }

    func annotate(_ id: Any?, _ values: [String: Any]) throws -> [String: Any] {
        guard let id = RideStore.validID(id), var summary = read(summaryURL(id)) as? [String: Any] else {
            throw Failure.invalid("Unknown ride")
        }
        summary.merge(try RideStore.feedback(values)) { _, new in new }
        try write(summary, to: summaryURL(id))
        return summary
    }

    func delete(_ id: Any?) throws -> [String: Any] {
        guard let id = RideStore.validID(id) else { throw Failure.invalid("Invalid ride ID") }
        try RideStore.require(files.fileExists(atPath: summaryURL(id).path), "Unknown ride")
        try files.removeItem(at: summaryURL(id))
        try? files.removeItem(at: samplesURL(id))
        return ["id": id, "deleted": true]
    }

    func ride(_ id: String) -> [String: Any]? {
        guard let id = RideStore.validID(id), var summary = read(summaryURL(id)) as? [String: Any],
              let samples = read(samplesURL(id)) as? [Any] else { return nil }
        summary["samples"] = samples
        return summary
    }

    /// The home screen: today's date on this device and the last hundred rides. Sessions from a
    /// coach need a Viro server, so the app has none.
    func agenda() -> [String: Any] {
        let names = (try? files.contentsOfDirectory(atPath: folder.path)) ?? []
        let rides = names.filter { $0.hasSuffix(".json") && !$0.hasSuffix(".samples.json") }
            .compactMap { read(folder.appendingPathComponent($0)) as? [String: Any] }
            .sorted { (RideStore.number($0["startedAt"]) ?? 0) > (RideStore.number($1["startedAt"]) ?? 0) }
        return ["date": RideStore.day(now()), "today": NSNull(), "upcoming": [Any](),
                "history": Array(rides.prefix(100))]
    }

    /// The calendar day on this device, as YYYY-MM-DD.
    static func day(_ date: Date) -> String {
        let day = DateFormatter()
        day.calendar = Calendar(identifier: .gregorian)
        day.locale = Locale(identifier: "en_US_POSIX")
        day.dateFormat = "yyyy-MM-dd"
        return day.string(from: date)
    }
}
