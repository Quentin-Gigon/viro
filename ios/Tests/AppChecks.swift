// Offline check of the copy of Viro inside the app: the real studio/ pages served at viro://app/ by
// LocalSite, the app's content rules and Bluetooth shim, and a ride saved to a temporary ride log.
// This target has no Bluetooth manager. A request to open hardware fails the check.
import AppKit
import Foundation
import WebKit

@MainActor
final class AppChecks: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    private let site = TrustedSite.builtIn
    private var web: WKWebView!
    private var phone: WKWebView?
    private var timeout: Timer?
    private var paired: [[String: Any]] = [] // what the app gives its page back after a reload
    private var reloaded = false
    private let log = FileManager.default.temporaryDirectory.appendingPathComponent("viro-app-check-" + UUID().uuidString)

    func run() async throws {
        let directory = URL(fileURLWithPath: ".build/ContentRules", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let store = WKContentRuleListStore(url: directory)!
        let rules = try await store.compileContentRuleList(forIdentifier: "AppChecks",
                                                          encodedContentRuleList: site.contentRules())!
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.setURLSchemeHandler(LocalSite(root: URL(fileURLWithPath: "../studio", isDirectory: true),
                                             store: try RideStore(folder: log), remote: .shared,
                                             ai: OwnAI(file: log.appendingPathComponent("ai.json"))),
                                   forURLScheme: TrustedSite.builtInScheme)
        let content = config.userContentController
        content.add(rules)
        content.addScriptMessageHandler(self, contentWorld: .page, name: "ride")
        let source = try String(contentsOfFile: "Ride/Bluetooth.js", encoding: .utf8)
        let json = try JSONEncoder().encode(site.origin)
        content.addUserScript(WKUserScript(source: source + "(\(String(decoding: json, as: UTF8.self)));",
                                           injectionTime: .atDocumentStart, forMainFrameOnly: true, in: .page))
        web = WKWebView(frame: .init(x: 0, y: 0, width: 1150, height: 810), configuration: config)
        web.navigationDelegate = self
        timeout = Timer.scheduledTimer(withTimeInterval: 45, repeats: false) { _ in self.finish("timed out") }
        web.load(URLRequest(url: site.startURL, timeoutInterval: 15))
    }

    /// What a script in the page threw. WebKit's own text only says that there was something.
    private func reason(_ error: Error) -> String {
        (error as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String ?? error.localizedDescription
    }

    private func finish(_ failure: String?) -> Never {
        try? FileManager.default.removeItem(at: log)
        if let failure { print("App check failed:", failure); exit(1) }
        print("PASS  Viro inside the app: pages, ten courses, artwork, Bluetooth surface, ride log, no network, a phone remote that chooses the ride, and a trainer and an imported course that outlast a reload")
        exit(0)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if webView === phone { return decisionHandler(.allow) }
        decisionHandler(site.accepts(action.request.url) && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { finish(error.localizedDescription) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(error.localizedDescription)
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView === web else { return }
        if reloaded { return checkDevices() }
        webView.callAsyncJavaScript("""
        const check = (ok, why) => { if (!ok) throw Error(why); };
        for(let i=0; i<80 && document.querySelectorAll('.route-card').length<10; i++) await new Promise(r=>setTimeout(r,120));
        check(document.querySelectorAll('.route-card').length===10, 'Courses failed to load');
        check(location.origin==='viro://app' && isSecureContext, 'Wrong origin');
        check(typeof navigator.bluetooth?.requestDevice==='function', 'Native bridge unavailable');
        check(!document.querySelector('.pill.warning'), 'The page reports itself offline');
        check(document.querySelector('.under-hero [data-action=remote]'), 'The phone remote is missing');
        const missing = () => [...document.querySelectorAll('.hero img, .thumb img')].filter(img=>!img.naturalWidth).map(img=>img.src);
        for(let i=0; i<80 && missing().length; i++) await new Promise(r=>setTimeout(r,120));
        check(!missing().length, 'Artwork missing: '+missing());
        const get = async path => { const r = await fetch('/api/'+path,{cache:'no-store'}); check(r.ok, 'GET '+path); return r.json(); };
        const post = async (path, body) => {
          const r = await fetch('/api/'+path,{method:'POST',cache:'no-store',body:JSON.stringify(body),headers:{'Content-Type':'application/json'}});
          return { status: r.status, body: await r.json() };
        };
        let agenda = await get('agenda');
        check(agenda.app===true && agenda.linked===false && agenda.today===null && agenda.history.length===0, 'Unexpected first agenda');
        check(/^\\d{4}-\\d\\d-\\d\\d$/.test(agenda.date), 'Bad date');
        check((await get('strava/config')).ready===false, 'Strava reported ready');
        const own = await get('ai');
        check(own.provider===null && own.signIn===false && own.waiting===false, 'Unexpected AI status');
        check(document.querySelector('.ai-card [data-action=ai]'), 'The AI coach button is missing');
        check((await post('ai/ask', {instructions:'a',input:'b',schema:{}})).body.error==='Connect your AI first.', 'An AI answered without being connected');
        check((await post('ai/key', {provider:'claude',key:'short'})).status===400, 'A bad key was accepted');
        check((await get('live'))===null, 'Live ride before one started');
        const start = Date.now() - 120000, samples = [];
        for (let i = 0; i < 90; i++) samples.push({ t: i + 1, at: start + (i + 1) * 1000, distance: (i + 1) * 8, speed: 8,
          altitude: 410, hr: 120 + i % 5, rpm: 88, watts: 150 + i % 7, target: 150 });
        const ride = { id: 'app-check-' + crypto.randomUUID(), source: 'trainer', title: 'App check', mode: 'guided', route: 'zurich',
          courseName: 'Zürich Lakefront', startedAt: start, endedAt: start + 95000, elapsed: 90, distance: 720, ascent: 3, samples };
        let saved = await post('ride', ride);
        check(saved.status===200 && saved.body.id===ride.id && saved.body.avgPower===153 && saved.body.np>0 && saved.body.onTarget===100, 'Save failed: '+JSON.stringify(saved.body));
        check((await post('ride', ride)).status===200, 'A repeated save must be accepted');
        check((await post('ride', {...ride, startedAt: start + 1})).status===400, 'A clashing ride ID was accepted');
        check((await post('ride', {...ride, id: 'short'})).body.error==='Invalid ride ID', 'A bad ID was accepted');
        const noted = await post('feedback', { id: ride.id, rpe: 6, note: '  steady   ride ' });
        check(noted.body.rpe===6 && noted.body.note==='steady ride', 'Feedback failed');
        agenda = await get('agenda');
        check(agenda.history.length===1 && agenda.history[0].note==='steady ride', 'Ride missing from history');
        const full = await get('ride/' + ride.id);
        check(full.samples.length===90 && full.samples[0].watts===150 && full.samples[0].block===undefined, 'Samples missing');
        check((await post('ride/delete', { id: ride.id })).body.deleted===true, 'Delete failed');
        check((await get('agenda')).history.length===0, 'Ride still listed');
        check((await fetch('/api/ride/' + ride.id)).status===404, 'Deleted ride still served');
        for (const path of ['/.git/config', '/routes/../../Ride/Info.plist', '/missing.mjs', '/api/nothing'])
          check((await fetch(path)).status===404, 'Served ' + path);
        // The content rules and the page's own policy both keep the app off the network.
        const outside = await fetch('https://example.com/', {mode:'no-cors'}).then(() => true, () => false);
        check(!outside, 'A request left the app');
        return true;
        """, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let value) where value as? Bool == true: self.checkPhone()
            case .failure(let error): self.finish(self.reason(error))
            default: self.finish("no result")
            }
        }
    }
    /// Open the panel in the app, then the scanned address in a second, ordinary web view.
    private func checkPhone() {
        Task { @MainActor in
            do {
                let found = try await web.callAsyncJavaScript("""
                document.querySelector('.under-hero [data-action=remote]').click();
                for (let i=0; i<60 && !document.querySelector('.remote-code img')?.naturalWidth; i++) await new Promise(r=>setTimeout(r,100));
                if (!document.querySelector('.remote-code img')?.naturalWidth) throw Error('No code: ' + document.querySelector('#phoneState')?.textContent);
                const r = await fetch('/api/remote', {method:'POST', body:'{}', headers:{'Content-Type':'application/json'}});
                return (await r.json()).url;
                """, arguments: [:], in: nil, contentWorld: .page) as? String
                guard let found, let url = URL(string: found), let key = url.fragment, key.count == 40 else { finish("no address for the phone") }
                // The same listener, over loopback, so the check does not depend on this Mac's network.
                let base = "http://127.0.0.1:\(url.port ?? 0)"
                func ask(_ method: String, _ path: String, key: String? = nil, body: String? = nil) async throws -> (Int, String) {
                    var request = URLRequest(url: URL(string: base + path)!, timeoutInterval: 5)
                    request.httpMethod = method
                    request.httpBody = body.map { Data($0.utf8) }
                    if let key { request.setValue(key, forHTTPHeaderField: "X-Viro-Key") }
                    let (data, response) = try await URLSession.shared.data(for: request)
                    return ((response as? HTTPURLResponse)?.statusCode ?? 0, String(decoding: data, as: UTF8.self))
                }
                @MainActor func expect(_ ok: Bool, _ why: String) { if !ok { finish("phone remote: " + why) } }
                for path in ["/api/screen", "/api/agenda", "/api/press"] {
                    expect(try await ask("GET", path).0 == 403, "no key was needed for " + path)
                    expect(try await ask("GET", path, key: String(repeating: "0", count: 40)).0 == 403, "a wrong key opened " + path)
                }
                for path in ["/api/agenda", "/api/live", "/api/remote", "/api/ai", "/api/ride/anything", "/index.html", "/app.mjs", "/../Ride/Info.plist", "/fonts/../app.mjs"] {
                    expect(try await ask("GET", path, key: key).0 == 404, "served " + path)
                }
                expect(try await ask("POST", "/api/ride", key: key, body: "{}").0 == 404, "a phone could save a ride")
                expect(try await ask("POST", "/api/press", key: key, body: #"{"id":"phone-check","action":"up"}"#).0 == 400, "a press without a ride")

                let view = WKWebView(frame: .init(x: 0, y: 0, width: 390, height: 844))
                phone = view
                view.navigationDelegate = self
                view.load(URLRequest(url: URL(string: base + "/#" + key)!))
                func onPhone(_ script: String) async throws -> Bool {
                    try await view.callAsyncJavaScript(script, arguments: [:], in: nil, contentWorld: .page) as? Bool ?? false
                }
                func inApp(_ script: String) async throws -> Bool {
                    try await web.callAsyncJavaScript(script, arguments: [:], in: nil, contentWorld: .page) as? Bool ?? false
                }
                /// Look again and again, for up to six seconds. A page that is still loading counts as no.
                @MainActor func wait(_ why: String, _ look: (String) async throws -> Bool, _ script: String) async throws {
                    for _ in 0..<40 {
                        if (try? await look(script)) == true { return }
                        try await Task.sleep(nanoseconds: 150_000_000)
                    }
                    expect(false, why)
                }
                // A web view outside a window counts as hidden, and a hidden home screen is not offered to the phone.
                expect(try await inApp("return document.hidden && (await (await fetch('/api/live')).json()) === null"), "expected a hidden page")
                expect(try await ask("GET", "/api/screen", key: key).1 == "null", "a hidden home screen on the phone")
                _ = try await inApp("Object.defineProperty(document, 'hidden', { value: false }); return true")
                // Before a ride the phone shows the app's own home screen. No trainer here, so it cannot start one.
                try await wait("no home screen on the phone", onPhone, """
                return !document.getElementById('remoteHome').hidden && document.getElementById('homeTitle').textContent === 'Connect the trainer'
                  && document.getElementById('homeStart').disabled && document.querySelectorAll('#homeCourse option').length === 10
                """)
                try await wait("the app never saw the phone", inApp,
                               "return document.querySelector('#phoneState').textContent === 'Phone connected. Choose your ride there or here.'")
                expect(try await inApp("return (await (await fetch('/api/live')).json()) === null"), "the home screen passed for a ride")
                _ = try await onPhone("""
                const list = document.getElementById('homeWorkout'); list.value = 'recovery';
                list.dispatchEvent(new Event('change')); return true
                """)
                try await wait("the choice never reached the app", inApp,
                               "return !document.getElementById('sheet').open && document.querySelector('h1').textContent === 'Easy spin'")
                try await wait("the phone lost its choice", onPhone, """
                return document.getElementById('homeWorkout').value === 'recovery' && /^20 min · /.test(document.getElementById('homeAbout').textContent)
                """)
                let screen = try JSONSerialization.jsonObject(with: Data(try await ask("GET", "/api/screen", key: key).1.utf8)) as? [String: Any]
                let home = screen?["id"] as? String ?? ""
                for (press, status) in [(#""action":"course","pick":"alpine""#, 200), (#""action":"course","pick":"a b""#, 400),
                                        (#""action":"course""#, 400), (#""action":"mode","pick":7"#, 400), (#""action":"up""#, 400)] {
                    expect(try await ask("POST", "/api/press", key: key, body: "{\"id\":\"\(home)\",\(press)}").0 == status, "press " + press)
                }
                try await wait("the course never reached the app", inApp,
                               "return document.querySelector('.route-card[aria-pressed=true]').dataset.id === 'alpine'")
                func rider(_ phase: String, ack: Int = 0) async throws -> [String: Any] {
                    try await web.callAsyncJavaScript("""
                    const r = await fetch('/api/live', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({
                      key: window.liveKey, ack, value: {id:'phone-check', demo:false, phase, title:'Check', course:'Zürich', step:'Steady', mode:'erg',
                      erg:true, canErg:true, adjust:'150 W', watts:151, rpm:88, hr:130, target:150, elapsed:61, remaining:30,
                      message: phase === 'paused' ? 'Pedal to carry on.' : '', ready:true, canSkip:true, panels:true, cues:true}})});
                    const packet = await r.json(); window.liveKey = packet.key; return packet;
                    """, arguments: ["phase": phase, "ack": ack], in: nil, contentWorld: .page) as? [String: Any] ?? [:]
                }
                // A ride takes the phone over from the home screen.
                _ = try await rider("active")
                try await wait("the phone never showed the ride", onPhone, """
                return document.getElementById('remoteWatts').textContent === '151' && !document.getElementById('remoteNow').hidden
                  && document.getElementById('remoteHome').hidden
                """)
                expect(try await onPhone("document.getElementById('remUp').click(); return true"), "no button")
                var packet: [String: Any] = [:]
                for _ in 0..<20 where (packet["commands"] as? [Any] ?? []).isEmpty {
                    try await Task.sleep(nanoseconds: 100_000_000)
                    packet = try await rider("active")
                }
                let press = (packet["commands"] as? [[String: Any]])?.first
                expect(press?["action"] as? String == "up", "the press never reached the ride")
                packet = try await rider("paused", ack: press?["n"] as? Int ?? 0)
                expect((packet["commands"] as? [Any])?.isEmpty == true, "a handled press came back")
                expect(try await ask("POST", "/api/press", key: key, body: #"{"id":"phone-check","action":"up"}"#).0 == 400, "a shift while paused")
                // Paused: the phone says why and offers Resume, and the press arrives.
                var shown = false
                for _ in 0..<40 where !shown {
                    try await Task.sleep(nanoseconds: 150_000_000)
                    _ = try await rider("paused")
                    shown = try await onPhone("return !document.getElementById('remResume').hidden && document.getElementById('remPause').hidden && document.getElementById('remoteStatus').textContent === 'Pedal to carry on.'")
                }
                expect(shown, "no Resume on the phone while paused")
                _ = try await onPhone("document.getElementById('remResume').click(); return true")
                packet = [:]
                for _ in 0..<20 where (packet["commands"] as? [Any] ?? []).isEmpty {
                    try await Task.sleep(nanoseconds: 100_000_000)
                    packet = try await rider("paused")
                }
                expect(((packet["commands"] as? [[String: Any]])?.first)?["action"] as? String == "resume", "Resume never reached the ride")
                expect(try await inApp("return document.querySelector('[data-action=beginPair]').textContent.trim() === 'Connect trainer'"), "a trainer nobody chose")
                _ = try await inApp("localStorage.setItem('sihl-trainer', 'chosen-before'); return true")
                _ = try await inApp(#"""
                const point = (lat, ele) => `<trkpt lat="${lat}" lon="8.1"><ele>${ele}</ele></trkpt>`;
                const files = new DataTransfer();
                files.items.add(new File([`<gpx><trk><name>My climb</name><trkseg>${point(47.1, 500)}${point(47.11, 560)}</trkseg></trk></gpx>`], 'climb.gpx'));
                const input = document.getElementById('gpxFile'); input.files = files.files;
                input.dispatchEvent(new Event('change')); return true
                """#)
                try await wait("the imported course never came", inApp, "return document.querySelectorAll('.route-card').length === 11")
                // It is on the screen a moment before it is on the disk.
                try await Task.sleep(nanoseconds: 500_000_000)
                paired = [["id": "chosen-before", "name": "KICKR test"]]
                reloaded = true
                web.reload()
            } catch { finish("phone remote: \(error)") }
        }
    }
    /// The page has been reloaded. The trainer the rider chose before is one tap away, with no pairing sheet, and the
    /// course they imported is still chosen.
    private func checkDevices() {
        web.callAsyncJavaScript("""
        const look = action => document.querySelector(`[data-action=${action}]`)?.textContent.trim();
        for (let i=0; i<60 && look('beginPair')!=='Reconnect trainer'; i++) await new Promise(r=>setTimeout(r,100));
        if (look('beginPair')!=='Reconnect trainer') throw Error('The trainer was forgotten: ' + look('beginPair'));
        const course = document.querySelector('.route-card[aria-pressed=true]');
        if (document.querySelectorAll('.route-card').length!==11 || !course.textContent.includes('My climb'))
          throw Error('The imported course was forgotten: ' + course.textContent);
        document.querySelector('[data-action=devices]').click();
        const row = document.querySelector('.device-row').textContent;
        if (!row.includes('KICKR test') || look('trainer')!=='Reconnect' || look('newTrainer')!=='Choose another trainer' || look('strap')!=='Pair')
          throw Error('Unexpected device list: ' + document.getElementById('sheet').textContent);
        return true;
        """, arguments: [:], in: nil, in: .page) { result in
            if case .failure(let error) = result { self.finish("after a reload: " + self.reason(error)) }
            self.finish(nil)
        }
    }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor (Any?, String?) -> Void) {
        let origin = message.frameInfo.securityOrigin
        guard let body = message.body as? [String: Any], let command = body["command"] as? String,
              ["screen", "getDevices"].contains(command),
              site.accepts(scheme: origin.protocol, host: origin.host, port: origin.port) else {
            finish("unexpected hardware or share request, or a wrong origin")
        }
        replyHandler(command == "getDevices" ? paired : nil, nil)
    }
}

@main
struct RunAppChecks {
    @MainActor static func main() {
        let application = NSApplication.shared
        application.setActivationPolicy(.prohibited)
        let test = AppChecks()
        Task { @MainActor in
            do { try await test.run() } catch { print("App check failed:", error); exit(1) }
        }
        application.run()
    }
}
