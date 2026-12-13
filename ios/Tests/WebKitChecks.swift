// Offline macOS WebKit integration check. A synthetic GATT endpoint replaces all hardware.
import AppKit
import Foundation
import WebKit

@MainActor
final class WebKitChecks: NSObject, WKScriptMessageHandlerWithReply {
    private let site = TrustedSite(CommandLine.arguments.contains("--custom-port")
                                   ? "https://ride.example:8443/studio/" : "https://ride.example/studio/")!
    private let epoch = UUID().uuidString
    private var web: WKWebView!
    private var received = Set<String>()
    private var deadline: Timer?

    func run() async throws {
        let directory = URL(fileURLWithPath: ".build/ContentRules", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let store = WKContentRuleListStore(url: directory)!
        let rules = try await store.compileContentRuleList(forIdentifier: "WebKitChecks",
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
        web = WKWebView(frame: .init(x: 0, y: 0, width: 400, height: 600), configuration: config)
        deadline = Timer.scheduledTimer(withTimeInterval: 15, repeats: false) { _ in
            print("WebKit check timed out")
            exit(1)
        }
        web.loadHTMLString("""
        <!doctype html><html><head><meta charset="utf-8"></head><body><main id="main"></main>
        <script>
        const report = result => window.webkit.messageHandlers.ride.postMessage({ command: 'report', result });
        addEventListener('DOMContentLoaded', async () => {
          try {
            if (!navigator.bluetooth) throw Error('Bridge missing');
            document.body.className = 'riding';
            const a = document.createElement('a');
            a.download = 'ride.tcx';
            a.href = URL.createObjectURL(new Blob(['<TrainingCenterDatabase></TrainingCenterDatabase>']));
            a.click();
            URL.revokeObjectURL(a.href);
            // This is an in-memory page with a fake message handler and no native Bluetooth manager.
            Object.defineProperty(navigator, 'userActivation', { value: { isActive: true } });
            const request = () => navigator.bluetooth.requestDevice({ filters: [{ services: [0x1826] }] });
            try {
              await request();
              throw Error('A cancelled request unexpectedly resolved');
            } catch (error) {
              if (error.name !== 'NotFoundError') throw error;
            }
            const d = await request();
            const s = await d.gatt.connect();
            const svc = await s.getPrimaryService(0x1826);
            const ch = await svc.getCharacteristic(0x2ad9);
            ch.addEventListener('characteristicvaluechanged', e => {
              if (e.target.value.getUint8(0) === 128) {
                document.body.className = '';
                report('success');
              }
            });
            await ch.startNotifications();
            await ch.writeValueWithResponse(new DataView(Uint8Array.of(88, 0, 44).buffer, 1, 1));
          } catch (error) { report(error.message); }
        });
        </script></body></html>
        """, baseURL: site.startURL)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler reply: @escaping @MainActor (Any?, String?) -> Void) {
        let frame = message.frameInfo, origin = frame.securityOrigin
        guard let body = message.body as? [String: Any], let command = body["command"] as? String,
              frame.isMainFrame, message.webView === web, site.accepts(web.url), site.accepts(frame.request.url),
              site.accepts(scheme: origin.protocol, host: origin.host, port: origin.port) else {
            print("Unexpected WebKit message or security origin")
            exit(1)
        }
        received.insert(command)
        switch command {
        case "shareFailed":
            print("Failed to read a same-origin blob")
            exit(1)
        case "report":
            guard body["result"] as? String == "success" else { print("Bridge check failed", body["result"] ?? ""); exit(1) }
            reply(nil, nil)
        case "screen":
            received.insert(body["mode"] as! String)
            reply(nil, nil)
        case "share":
            guard let file = RideFile(message: body, site: site), file.name == "ride.tcx" else {
                print("Invalid ride file")
                exit(1)
            }
            reply(nil, nil)
        case "requestDevice":
            guard DeviceRequest(body)?.services == [RideProfile.fitnessMachine] else { print("Invalid BLE filter"); exit(1) }
            if received.insert("cancelled").inserted {
                reply(nil, "NotFoundError|Pairing cancelled.")
            } else {
                reply(["id": "mock", "name": "Synthetic"], nil)
            }
        case "connect": reply(epoch, nil)
        case "write":
            guard body["data"] as? String == "AA==", body["epoch"] as? String == epoch,
                  bluetoothID(body["characteristic"]) == RideProfile.controlPoint else {
                print("Wrong control point write")
                exit(1)
            }
            reply(nil, nil)
            let event: [String: Any] = ["type": "value", "id": "mock", "epoch": epoch, "service": "1826",
                                        "characteristic": "2AD9", "data": "gAAB"]
            web.callAsyncJavaScript(
                "if (window === window.top && location.origin === origin) window.__rideBluetoothEvent?.(token, event)",
                arguments: ["origin": site.origin, "token": body["session"]!, "event": event],
                in: nil, in: .page, completionHandler: nil)
        default: reply(nil, nil)
        }
        if ["report", "share", "ride", "home", "connect", "requestDevice", "write"].allSatisfy(received.contains) {
            print("PASS  WebKit injection, cancellation, GATT request/reply, notifications, wake state and TCX blob")
            exit(0)
        }
    }
}

@main
struct RunChecks {
    @MainActor static func main() {
        let application = NSApplication.shared
        application.setActivationPolicy(.prohibited)
        let test = WebKitChecks()
        Task { @MainActor in
            do { try await test.run() } catch { print("WebKit failed", error); exit(1) }
        }
        application.run()
    }
}
