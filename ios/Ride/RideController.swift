import UIKit
import WebKit

/// The content controller retains its message handler. Keep the owning view controller weak.
@MainActor
private final class Inbox: NSObject, WKScriptMessageHandlerWithReply {
    weak var controller: RideController?
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor (Any?, String?) -> Void) {
        guard let controller else { return replyHandler(nil, "AbortError|Ride closed.") }
        controller.receive(message, reply: replyHandler)
    }
}

@MainActor
final class RideController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private let bluetooth = BluetoothHub()
    private let preferences = UserDefaults.standard
    private let indicator = UIActivityIndicatorView(style: .large)
    private var address: AddressView?
    private var site: TrustedSite?
    private var web: WKWebView?
    private var active = false
    private var committed = false
    private var loadID = UUID()
    private var pageToken: String?
    private var screen = "home"
    private var delayedDisconnects: [BridgeMessage] = []
    private var sharedDirectory: URL?
    private let shareRoot = FileManager.default.temporaryDirectory.appendingPathComponent("RideShares", isDirectory: true)

    private var trusted: Bool {
        active && committed && site?.accepts(web?.url) == true
    }

    // An owner can add a default to a private build. Public builds have no preconfigured site.
    private var savedAddress: String? {
        preferences.string(forKey: "rideAddress") ?? Bundle.main.object(forInfoDictionaryKey: "SihlPersonalURL") as? String
    }

    override var keyCommands: [UIKeyCommand]? {
        let options = UIKeyCommand(input: ",", modifierFlags: .command, action: #selector(menu))
        options.discoverabilityTitle = "Ride address and reload"
        return [options]
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .rideBackdrop
        indicator.color = .rideAccent
        indicator.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(indicator)
        NSLayoutConstraint.activate([
            indicator.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            indicator.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
        let tap = UITapGestureRecognizer(target: self, action: #selector(menu))
        tap.numberOfTouchesRequired = 2
        tap.numberOfTapsRequired = 2
        tap.cancelsTouchesInView = false
        view.addGestureRecognizer(tap)
        bluetooth.isTrusted = { [weak self] in self?.trusted == true }
        bluetooth.sendEvent = { [weak self] event in self?.send(event) }
        try? FileManager.default.removeItem(at: shareRoot) // Clean up any interrupted share from a prior launch.
    }

    func activate() {
        active = true
        if preferences.bool(forKey: "editAddress") {
            preferences.removeObject(forKey: "editAddress")
            setup()
        } else if address == nil && site == nil {
            if let saved = savedAddress, let configured = TrustedSite(saved) {
                open(configured)
            } else { setup() }
        }
        if trusted {
            bluetooth.resumeIfNeeded()
            delayedDisconnects.forEach(send)
            delayedDisconnects.removeAll()
        }
        updateIdleTimer()
    }

    func deactivate() {
        active = false
        updateIdleTimer()
    }

    func suspend() {
        deactivate()
        bluetooth.disconnectAll(revoke: false)
    }

    private func updateIdleTimer() {
        UIApplication.shared.isIdleTimerDisabled = trusted && screen != "home"
        let riding = committed && screen == "ride"
        overrideUserInterfaceStyle = riding ? .dark : .light
        view.backgroundColor = riding ? .black : .rideBackdrop
        setNeedsStatusBarAppearanceUpdate()
    }

    private func resetDocument() {
        committed = false
        screen = "home"
        pageToken = nil
        delayedDisconnects.removeAll()
        bluetooth.disconnectAll(revoke: true)
        presentedViewController?.dismiss(animated: false)
        if let sharedDirectory {
            try? FileManager.default.removeItem(at: sharedDirectory)
            self.sharedDirectory = nil
        }
        updateIdleTimer()
    }

    func stop() {
        loadID = UUID()
        resetDocument()
        site = nil
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        web?.stopLoading()
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "ride", contentWorld: .page)
        web?.removeFromSuperview()
        web = nil
        indicator.stopAnimating()
    }

    @objc private func menu() {
        guard site != nil, presentedViewController == nil else { return }
        let options = UIAlertController(title: "Sihl Ride", message: "Pause and save first. Reloading or changing the address closes the ride and disconnects your devices.", preferredStyle: .actionSheet)
        options.addAction(UIAlertAction(title: "Change address", style: .default) { [weak self] _ in self?.setup() })
        options.addAction(UIAlertAction(title: "Reload ride", style: .destructive) { [weak self] _ in
            guard let self, let site = self.site else { return }
            self.open(site)
        })
        options.addAction(UIAlertAction(title: "Keep riding", style: .cancel))
        anchor(options)
        present(options, animated: true)
    }

    private func anchor(_ controller: UIViewController) {
        controller.popoverPresentationController?.sourceView = view
        controller.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.midY,
                                                                      width: 1, height: 1)
        controller.popoverPresentationController?.permittedArrowDirections = []
    }

    private func setup(_ error: String? = nil) {
        stop()
        address?.removeFromSuperview()
        let form = AddressView(saved: savedAddress, error: error)
        address = form
        form.onOpen = { [weak self] configured in
            self?.preferences.set(configured.startURL.absoluteString, forKey: "rideAddress")
            self?.open(configured)
        }
        form.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(form)
        let safe = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            form.leadingAnchor.constraint(equalTo: safe.leadingAnchor), form.trailingAnchor.constraint(equalTo: safe.trailingAnchor),
            form.topAnchor.constraint(equalTo: safe.topAnchor), form.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor)
        ])
    }

    private func open(_ configured: TrustedSite) {
        stop()
        address?.removeFromSuperview()
        address = nil
        site = configured
        indicator.startAnimating()
        let currentLoad = loadID
        do {
            let rules = try configured.contentRules()
            WKContentRuleListStore.default().compileContentRuleList(
                forIdentifier: "RideOrigin", encodedContentRuleList: rules
            ) { [weak self] list, _ in
                guard let self, self.loadID == currentLoad else { return }
                guard let list else { return self.setup("The address filter could not be enabled.") }
                self.install(configured, rules: list)
            }
        } catch { setup("The address filter could not be created.") }
    }

    private func install(_ configured: TrustedSite, rules: WKContentRuleList) {
        guard let script = Bundle.main.url(forResource: "Bluetooth", withExtension: "js"),
              let source = try? String(contentsOf: script, encoding: .utf8),
              let json = try? JSONEncoder().encode(configured.origin) else {
            return setup("The Bluetooth interface is missing from this build.")
        }
        let configuration = WKWebViewConfiguration()
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        configuration.allowsInlineMediaPlayback = true
        configuration.allowsAirPlayForMediaPlayback = false
        let content = configuration.userContentController
        content.add(rules)
        let inbox = Inbox()
        inbox.controller = self
        content.addScriptMessageHandler(inbox, contentWorld: .page, name: "ride")
        content.addUserScript(WKUserScript(source: source + "(\(String(decoding: json, as: UTF8.self)));",
                                           injectionTime: .atDocumentStart, forMainFrameOnly: true, in: .page))
        let browser = WKWebView(frame: .zero, configuration: configuration)
        browser.navigationDelegate = self
        browser.uiDelegate = self
        browser.allowsLinkPreview = false
        browser.allowsBackForwardNavigationGestures = false
        browser.isOpaque = false
        browser.backgroundColor = .rideBackdrop
        browser.scrollView.contentInsetAdjustmentBehavior = .never
        browser.scrollView.bounces = false
        browser.translatesAutoresizingMaskIntoConstraints = false
        web = browser
        view.insertSubview(browser, belowSubview: indicator)
        let safe = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            browser.topAnchor.constraint(equalTo: safe.topAnchor), browser.bottomAnchor.constraint(equalTo: safe.bottomAnchor),
            browser.leadingAnchor.constraint(equalTo: safe.leadingAnchor), browser.trailingAnchor.constraint(equalTo: safe.trailingAnchor)
        ])
        browser.load(URLRequest(url: configured.startURL, timeoutInterval: 30))
    }

    // Reject redirects, iframe navigations, new windows, external schemes and unmediated downloads.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let allow = webView === web && action.sourceFrame.isMainFrame && action.targetFrame?.isMainFrame == true
            && !action.shouldPerformDownload && site?.accepts(action.request.url) == true
        decisionHandler(allow ? .allow : .cancel)
        if !allow, webView === web, !committed, action.targetFrame?.isMainFrame == true,
           site?.accepts(action.request.url) != true {
            setup("The ride tried to leave the trusted address. Enter the final HTTPS address directly.")
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        guard webView === web, response.isForMainFrame else { return decisionHandler(.cancel) }
        guard site?.accepts(response.response.url) == true, response.canShowMIMEType,
              let http = response.response as? HTTPURLResponse, (200...299).contains(http.statusCode),
              ["text/html", "application/xhtml+xml"].contains(http.mimeType ?? ""),
              http.value(forHTTPHeaderField: "Content-Disposition")?.lowercased().hasPrefix("attachment") != true else {
            decisionHandler(.cancel)
            return setup("The server didn’t return a ride page at the trusted address. Check the path and connection.")
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        guard webView === web else { return }
        resetDocument()
        indicator.startAnimating()
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        guard webView === web, site?.accepts(webView.url) == true else { return }
        committed = true
        updateIdleTimer()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if webView === web { indicator.stopAnimating() }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        webViewFailure(webView, error)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        webViewFailure(webView, error)
    }

    private func webViewFailure(_ browser: WKWebView, _ error: Error) {
        guard browser === web, (error as NSError).code != NSURLErrorCancelled else { return }
        setup("Couldn’t open the ride. Check the address, network and HTTPS certificate, then try again.")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if webView === web { setup("The ride closed unexpectedly. You can reopen it below.") }
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(.deny)
    }

    fileprivate func receive(_ message: WKScriptMessage, reply: @escaping BridgeReply) {
        let frame = message.frameInfo
        let origin = frame.securityOrigin
        guard trusted, let site, message.webView === web, frame.isMainFrame, site.accepts(frame.request.url),
              site.accepts(scheme: origin.protocol, host: origin.host, port: origin.port),
              let body = message.body as? BridgeMessage, let command = body["command"] as? String,
              let token = body["session"] as? String, UUID(uuidString: token) != nil,
              pageToken == nil || pageToken == token else {
            return reply(nil, "SecurityError|The ride page is no longer active.")
        }
        pageToken = token
        switch command {
        case "screen":
            guard let mode = body["mode"] as? String, ["ride", "remote", "home"].contains(mode) else {
                return reply(nil, "DataError|Invalid screen.")
            }
            screen = mode
            updateIdleTimer()
            reply(nil, nil)
        case "share":
            guard let file = RideFile(message: body, site: site), presentedViewController == nil else {
                return reply(nil, "DataError|Invalid or unavailable ride file.")
            }
            do { try share(file); reply(nil, nil) }
            catch { reply(nil, "OperationError|Could not prepare this ride file.") }
        case "shareFailed":
            if presentedViewController == nil {
                let alert = UIAlertController(title: "Couldn’t share the file", message: "Save a FIT, TCX or ZWO file of up to 16 MB from this ride.", preferredStyle: .alert)
                alert.addAction(UIAlertAction(title: "OK", style: .default))
                present(alert, animated: true)
            }
            reply(nil, nil)
        default:
            bluetooth.handle(command, body, site: site, presenter: self, reply: reply)
        }
    }

    private func send(_ event: BridgeMessage) {
        guard committed, let pageToken, let site, let web, site.accepts(web.url) else { return }
        guard active else {
            if event["type"] as? String == "disconnected" { delayedDisconnects.append(event) }
            return
        }
        web.callAsyncJavaScript(
            "if (window === window.top && location.origin === origin) window.__rideBluetoothEvent?.(token, event)",
            arguments: ["origin": site.origin, "token": pageToken, "event": event], in: nil, in: .page,
            completionHandler: nil)
    }

    private func share(_ file: RideFile) throws {
        let directory = shareRoot.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let url = directory.appendingPathComponent(file.name, isDirectory: false)
        do { try file.data.write(to: url, options: [.atomic, .completeFileProtection]) }
        catch { try? FileManager.default.removeItem(at: directory); throw error }
        let activity = UIActivityViewController(activityItems: [url], applicationActivities: nil)
        sharedDirectory = directory
        activity.completionWithItemsHandler = { [weak self] _, _, _, _ in
            try? FileManager.default.removeItem(at: directory)
            if self?.sharedDirectory == directory { self?.sharedDirectory = nil }
        }
        anchor(activity)
        present(activity, animated: true)
    }
}
