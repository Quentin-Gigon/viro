// Offline check of the copy of Viro inside the app: the real studio/ pages served at viro://app/ by
// LocalSite, the app's content rules and Bluetooth shim, a ride saved to a temporary ride log and a preview ride
// opened from the home screen.
// This target has no Bluetooth manager. A request to open hardware fails the check.
import AppKit
import Foundation
import WebKit

@MainActor
final class AppChecks: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    private let site = TrustedSite.builtIn
    private var web: WKWebView!
    private var timeout: Timer?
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
                                             store: try RideStore(folder: log)),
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
        timeout = Timer.scheduledTimer(withTimeInterval: 30, repeats: false) { _ in self.finish("timed out") }
        web.load(URLRequest(url: site.startURL, timeoutInterval: 15))
    }

    private func finish(_ failure: String?) -> Never {
        try? FileManager.default.removeItem(at: log)
        if let failure { print("App check failed:", failure); exit(1) }
        print("PASS  Viro inside the app: pages, four courses, artwork, Bluetooth surface, ride log, no network and a preview ride")
        exit(0)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(site.accepts(action.request.url) && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { finish(error.localizedDescription) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(error.localizedDescription)
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.callAsyncJavaScript("""
        const check = (ok, why) => { if (!ok) throw Error(why); };
        for(let i=0; i<80 && document.querySelectorAll('.route-card').length<4; i++) await new Promise(r=>setTimeout(r,120));
        check(document.querySelectorAll('.route-card').length===4, 'Courses failed to load');
        check(location.origin==='viro://app' && isSecureContext, 'Wrong origin');
        check(typeof navigator.bluetooth?.requestDevice==='function', 'Native bridge unavailable');
        check(!document.querySelector('.pill.warning'), 'The page reports itself offline');
        check(!document.querySelector('[data-action=remote]'), 'The phone remote is offered without a server');
        check([...document.querySelectorAll('.hero img, .thumb img')].every(img=>img.naturalWidth), 'Artwork missing');
        const get = async path => { const r = await fetch('/api/'+path,{cache:'no-store'}); check(r.ok, 'GET '+path); return r.json(); };
        const post = async (path, body) => {
          const r = await fetch('/api/'+path,{method:'POST',cache:'no-store',body:JSON.stringify(body),headers:{'Content-Type':'application/json'}});
          return { status: r.status, body: await r.json() };
        };
        let agenda = await get('agenda');
        check(agenda.app===true && agenda.linked===false && agenda.today===null && agenda.history.length===0, 'Unexpected first agenda');
        check(/^\\d{4}-\\d\\d-\\d\\d$/.test(agenda.date), 'Bad date');
        check((await get('strava/config')).ready===false, 'Strava reported ready');
        check((await get('live'))===null, 'Live ride without a server');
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
        const noted = await post('feedback', { id: ride.id, rpe: 6, pain: 0, note: '  steady   ride ' });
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
        // Open a ride. Preview needs no trainer. A ride that fails to open goes back to the home screen with a message.
        const shown = id => !document.getElementById(id).hidden;
        document.querySelector('[data-action=demo]').click();
        for (let i=0; i<20 && !(shown('ride') && document.getElementById('gear')); i++) await new Promise(r=>setTimeout(r,100));
        await new Promise(r=>setTimeout(r,300));
        check(shown('ride') && !shown('site') && !shown('toast') && document.body.classList.contains('riding'),
          'A preview ride did not open: ' + (document.getElementById('toast').textContent || 'no message'));
        check(document.querySelector('#ride [data-action=pause]') && !document.querySelector('#ride [data-action=erg]')?.hidden,
          'The ride opened without its controls');
        return true;
        """, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let value) where value as? Bool == true: self.finish(nil)
            case .failure(let error):
                // WebKit's own description only says that an exception occurred. Its message names the failed check.
                let why = (error as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String
                self.finish(why ?? error.localizedDescription)
            default: self.finish("no result")
            }
        }
    }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor (Any?, String?) -> Void) {
        let origin = message.frameInfo.securityOrigin
        guard let body = message.body as? [String: Any], body["command"] as? String == "screen",
              site.accepts(scheme: origin.protocol, host: origin.host, port: origin.port) else {
            finish("unexpected hardware or share request, or a wrong origin")
        }
        replyHandler(nil, nil)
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
