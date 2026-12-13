// Read-only integration check of the installed HTTPS site with WebKit and its Bluetooth shim.
// This target has no Bluetooth manager. A request to open hardware fails the check.
import AppKit
import Foundation
import WebKit

@MainActor
final class HostedCheck: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    private let site: TrustedSite
    private var web: WKWebView!
    private var timeout: Timer?

    init(_ site: TrustedSite) { self.site = site }

    func run() async throws {
        let directory = URL(fileURLWithPath: ".build/ContentRules", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let store = WKContentRuleListStore(url: directory)!
        let rules = try await store.compileContentRuleList(forIdentifier: "HostedCheck",
                                                          encodedContentRuleList: site.contentRules())!
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let content = config.userContentController
        content.add(rules)
        content.addScriptMessageHandler(self, contentWorld: .page, name: "ride")
        let source = try String(contentsOfFile: "Ride/Bluetooth.js", encoding: .utf8)
        let json = try JSONEncoder().encode(site.origin)
        content.addUserScript(WKUserScript(source: source + "(\(String(decoding: json, as: UTF8.self)));",
                                           injectionTime: .atDocumentStart, forMainFrameOnly: true, in: .page))
        web = WKWebView(frame: .init(x: 0, y: 0, width: 1150, height: 810), configuration: config)
        web.navigationDelegate = self
        timeout = Timer.scheduledTimer(withTimeInterval: 24, repeats: false) { _ in
            print("Hosted check timed out")
            exit(1)
        }
        web.load(URLRequest(url: site.startURL, timeoutInterval: 15))
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(site.accepts(action.request.url) && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.callAsyncJavaScript("""
        for(let i=0; i<50 && document.querySelectorAll('.route-card').length<4; i++) await new Promise(r=>setTimeout(r,120));
        if(document.querySelectorAll('.route-card').length!==4)throw Error('Courses failed to load');
        if(typeof navigator.bluetooth?.requestDevice!=='function')throw Error('Native bridge unavailable');
        if(document.querySelector('.pill.warning'))throw Error('API unavailable');
        const response=await fetch('/api/agenda',{cache:'no-store'});
        if(!response.ok)throw Error('Bad agenda');
        const agenda=await response.json();
        if(agenda.today?.status==='ready' && !agenda.history.some(s=>s.workoutId===agenda.today.id)){
          if(document.querySelector('h1')?.textContent!==agenda.today.title)throw Error('Stale title');
          if(!document.querySelector('[data-action=beginPair]'))throw Error('Missing pairing action');
        }
        if(![...document.querySelectorAll('.hero img, .thumb img')].every(img=>img.naturalWidth))throw Error('Artwork missing');
        return true;
        """, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let value) where value as? Bool == true:
                print("PASS  Hosted WebKit, personal agenda, four courses, artwork and native Bluetooth surface")
                exit(0)
            case .failure(let error): print("Hosted check failed", error.localizedDescription)
            default: print("Hosted check failed")
            }
            exit(1)
        }
    }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor (Any?, String?) -> Void) {
        guard let body = message.body as? [String: Any], body["command"] as? String == "screen" else {
            print("Unexpected hardware or share request")
            exit(1)
        }
        replyHandler(nil, nil)
    }
}

@main
struct RunHosted {
    @MainActor static func main() {
        guard CommandLine.arguments.count == 2, let site = TrustedSite(CommandLine.arguments[1]) else {
            print("Pass the HTTPS address of a Sihl Ride server you own.")
            exit(1)
        }
        let application = NSApplication.shared
        application.setActivationPolicy(.prohibited)
        let test = HostedCheck(site)
        Task { @MainActor in
            do { try await test.run() } catch { print("WebKit failed", error); exit(1) }
        }
        application.run()
    }
}
