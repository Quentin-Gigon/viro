import Foundation
import CoreBluetooth
import WebKit

@main
struct PolicyChecks {
    static func check(_ condition: @autoclosure () -> Bool, _ message: String = #function,
                      line: UInt = #line) {
        guard condition() else { print("Policy check failed at \(line): \(message)"); exit(1) }
    }

    @MainActor
    static func main() async throws {
        let site = TrustedSite(" https://RIDE.example:443/studio/ ")!
        check(site.origin == "https://ride.example")
        check(site.startURL.absoluteString == "https://ride.example/studio/")
        check(site.accepts(URL(string: "https://ride.example:443/path?course=1")))
        check(site.accepts(scheme: "https", host: "ride.example", port: 0))
        check(site.accepts(scheme: "https", host: "RIDE.EXAMPLE", port: 443))
        for text in ["http://ride.example", "https://ride.example.bad", "https://a.ride.example",
                     "https://ride.example:80", "https://ride.example@other.example", "https://name@ride.example",
                     "data:text/plain,test", "file:///example", "blob:https://ride.example/file", "about:blank"] {
            check(!site.accepts(URL(string: text)), text)
        }
        for text in ["", "http://ride.example", "https:///no-host", "https://bad host.example",
                     "https://ride.example:0", "https://ride.example:99999", "https://ride.example:",
                     "https://ride.example?x", "https://ride.example#x", "https://user@ride.example",
                     "https://user:pass@ride.example", "https://ride.example\\@host.example",
                     "https://ride.example.", "https://127.1", "https://0177.0.0.1", "https://0x7f000001",
                     "https://ride%2eexample", "https://-ride.example", "https://ride.example:0443"] {
            check(TrustedSite(text) == nil, text)
        }
        let custom = TrustedSite("https://ride.example:8443/")!
        check(custom.accepts(URL(string: "https://ride.example:8443/api/data")))
        check(!custom.accepts(URL(string: "https://ride.example/")))
        check(!custom.accepts(scheme: "https", host: "ride.example", port: 0))
        check(!custom.accepts(scheme: "http", host: "ride.example", port: 8443))
        check(TrustedSite("https://127.0.0.1:8443/") != nil)
        let v6 = TrustedSite("https://[::1]:8443/")!
        check(v6.accepts(scheme: "https", host: "::1", port: 8443))

        // The copy of Viro inside the app has its own origin and accepts nothing else.
        let app = TrustedSite.builtIn
        check(app.isBuiltIn && !site.isBuiltIn)
        check(app.origin == "viro://app" && app.startURL.absoluteString == "viro://app/")
        check(app.accepts(URL(string: "viro://app/api/agenda")))
        check(app.accepts(scheme: "viro", host: "app", port: 0))
        check(app.acceptsDownload("blob:viro://app/" + UUID().uuidString))
        for text in ["viro://other/", "viro://app:80/", "viro://user@app/", "https://app/", "http://app/",
                     "viro://app.evil/", "VIRO://APP.example/", "file:///app/", "about:blank"] {
            check(!app.accepts(URL(string: text)), text)
            check(!site.accepts(URL(string: text)), text)
        }
        check(!app.accepts(URL(string: "https://ride.example/")))
        check(!app.accepts(scheme: "https", host: "app", port: 0))
        check(!app.accepts(scheme: "viro", host: "app", port: 443))
        check(!app.acceptsDownload("blob:https://ride.example/" + UUID().uuidString))
        check(TrustedSite("viro://app/") == nil, "Only native code may choose the app's own pages")
        let appRules = try JSONSerialization.jsonObject(with: Data(try app.contentRules().utf8)) as! [[String: Any]]
        let appFilter = try NSRegularExpression(pattern: (appRules[1]["trigger"] as! [String: String])["url-filter"]!)
        for (url, expected) in [("viro://app/app.mjs", true), ("blob:viro://app/x", true), ("viro://appx/", false),
                                ("https://app/", false), ("viro://app.evil/", false), ("https://example.com/viro://app/", false)] {
            let matched = appFilter.firstMatch(in: url, range: NSRange(url.startIndex..., in: url)) != nil
            check(matched == expected, url)
        }

        // Compile the very same resource policies as the app, without making any requests.
        let directory = URL(fileURLWithPath: ".build/ContentRules", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let store = WKContentRuleListStore(url: directory)!
        for (index, config) in [site, custom, v6].enumerated() {
            let encoded = try config.contentRules()
            let list = try await store.compileContentRuleList(forIdentifier: "Origin\(index)", encodedContentRuleList: encoded)
            check(list != nil)
            let rules = try JSONSerialization.jsonObject(with: Data(encoded.utf8)) as! [[String: Any]]
            let filter = (rules[1]["trigger"] as! [String: String])["url-filter"]!
            let regex = try NSRegularExpression(pattern: filter)
            for url in [config.startURL.absoluteString, config.origin + "/js/app.js",
                        "https://ride.example.evil/", "https://rideXexample/", "https://other.example/",
                        "http://ride.example/", "https://ride.example:9000/", "https://user@ride.example/"] {
                for resource in [url, "blob:" + url + UUID().uuidString] {
                    let matched = regex.firstMatch(in: resource, range: NSRange(resource.startIndex..., in: resource)) != nil
                    check(matched == config.accepts(URL(string: url)), resource)
                }
            }
        }

        let suffix = "-0000-1000-8000-00805f9b34fb"
        let ftms = "00001826" + suffix, cp = "00001818" + suffix, hr = "0000180d" + suffix, csc = "00001816" + suffix
        let filters: [[String: Any]] = [
            ["services": [ftms, cp]], ["namePrefix": "KICKR"], ["services": [hr], "namePrefix": "Strap"],
            ["company": 0x094a]
        ]
        let query = DeviceRequest(["filters": filters, "optionalServices": [csc]])!
        check(query.services == Set([ftms, cp, hr, csc].compactMap(bluetoothID)))
        check(query.matches(name: "KICKR test", services: [], company: nil))
        check(!query.matches(name: "other", services: [bluetoothID(hr)!], company: nil))
        check(query.matches(name: "Strap", services: [bluetoothID(hr)!], company: nil))
        check(!query.matches(name: "other", services: [bluetoothID(ftms)!], company: nil))
        check(query.matches(name: "", services: [bluetoothID(cp)!, bluetoothID(ftms)!], company: nil))
        check(query.matches(name: "", services: [], company: 0x094a))
        check(RideSide(manufacturerData: Data([0x4A, 0x09, 8, 0x13, 0x37])) == .left)
        check(RideSide(manufacturerData: Data([0x4A, 0x09, 7])) == .right)
        for bytes: [UInt8] in [[], [0x4A, 0x09], [0x4A, 0x09, 3], [0x4C, 0x00, 8], [0x09, 0x4A, 8]] {
            check(RideSide(manufacturerData: Data(bytes)) == nil)
        }
        check(RideSide.left.title("Zwift Ride") == "Zwift Ride · Left (choose this one)")
        check(bluetoothID("not a UUID") == nil)
        check(DeviceRequest(["filters": []]) == nil)
        check(DeviceRequest(["filters": [["namePrefix": ""]]]) == nil)
        check(DeviceRequest(["filters": [["services": ["bad"]]]]) == nil)
        check(DeviceRequest(["filters": [["services": ["00001234" + suffix]]]]) == nil)
        check(DeviceRequest(["filters": [["namePrefix": "test"]], "optionalServices": [1]]) == nil)
        check(DeviceRequest(["filters": [["services": [hr], "unknown": true]]]) == nil)
        check(RideProfile.canWrite(bluetoothID("00002ad9" + suffix)!, in: bluetoothID(ftms)!))
        check(!RideProfile.canWrite(bluetoothID("00002ad9" + suffix)!, in: bluetoothID(hr)!))
        check(!RideProfile.canWrite(bluetoothID("00002a37" + suffix)!, in: bluetoothID(ftms)!))
        check(RideProfile.canWrite(bluetoothID("00000003-19ca-4651-86e5-fa29dcdd09d1")!, in: RideProfile.ride))
        check(RideProfile.canWrite(bluetoothID("d273f683-d548-419d-b9d1-fa0472345229")!, in: RideProfile.openBike))

        // What the rider paired in the app's own pages: newest first, under a random ID that is not CoreBluetooth's.
        let suite = "viro-policy-checks", saved = UserDefaults(suiteName: suite)!
        saved.removePersistentDomain(forName: suite)
        check(PairedDevices.load(from: saved).isEmpty)
        let trainer = UUID(), strap = UUID()
        let first = PairedDevices.add(trainer, name: "KICKR test", services: [bluetoothID(ftms)!], to: saved)
        _ = PairedDevices.add(strap, name: "Strap", services: [bluetoothID(hr)!], to: saved)
        let again = PairedDevices.add(trainer, name: "KICKR test", services: [bluetoothID(cp)!], to: saved)
        check(again.id == first.id && again.id != trainer.uuidString)
        check(again.granted == Set([ftms, cp].compactMap(bluetoothID)))
        check(PairedDevices.load(from: saved).map(\.peripheral) == [trainer, strap])
        check(PairedDevices.load(from: saved).first == again)
        for n in 1...PairedDevices.limit { _ = PairedDevices.add(UUID(), name: "Device \(n)", services: [], to: saved) }
        check(PairedDevices.load(from: saved).count == PairedDevices.limit)
        check(!PairedDevices.load(from: saved).contains { $0.peripheral == trainer })
        saved.set(Data("not a list".utf8), forKey: PairedDevices.key)
        check(PairedDevices.load(from: saved).isEmpty)
        saved.removePersistentDomain(forName: suite)

        let source = "blob:https://ride.example/" + UUID().uuidString
        let xml = Data("<?xml version=\"1.0\"?>\n<TrainingCenterDatabase xmlns=\"urn:example\"></TrainingCenterDatabase>".utf8)
        let fit = Data([14, 0, 0, 0, 0, 0, 0, 0] + Array(".FIT".utf8) + [0, 0, 0, 0])
        func file(_ name: String, _ bytes: Data, from url: String) -> RideFile? {
            RideFile(message: ["source": url, "name": name, "data": bytes.base64EncodedString()], site: site)
        }
        check(file("Zürich-ride.tcx", xml, from: source)?.data == xml)
        check(file("test.FIT", fit, from: "https://ride.example/ride.fit")?.data == fit)
        for filename in ["../ride.fit", "/private.fit", ".hidden.fit", "test.exe", "ride.fit\n", "x\\r.fit", "foo..fit"] {
            check(file(filename, fit, from: source) == nil, filename)
        }
        for url in ["blob:https://ride.example.evil/" + UUID().uuidString, "blob:null/" + UUID().uuidString,
                    "blob:https://ride.example/not-a-uuid", "blob:https://ride.example:8443/" + UUID().uuidString,
                    "https://other.example/ride.tcx", "data:text/plain,file"] {
            check(file("ride.tcx", xml, from: url) == nil, url)
        }
        check(file("ride.tcx", fit, from: source) == nil)
        check(file("ride.fit", xml, from: source) == nil)
        let zwo = Data("<?xml version=\"1.0\"?>\n<workout_file><workout/></workout_file>".utf8)
        check(file("Lake.zwo", zwo, from: source)?.data == zwo)
        check(file("ride.tcx", zwo, from: source) == nil)
        check(file("ride.zwo", xml, from: source) == nil)
        print("PASS  HTTPS origins, compiled WebKit rules, BLE filtering, paired devices, write permissions and ride files")
    }
}
