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
        print("PASS  HTTPS origins, compiled WebKit rules, BLE filtering, write permissions and ride files")
    }
}
