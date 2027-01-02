import Foundation
import WebKit

/// Serves the copy of Viro inside the app at viro://app/, so the app rides with no server.
/// It answers the same `/api/` paths as `bridge/server.py`. Rides stay in the app's own folder.
/// `PhoneRemote` lets a phone on the same Wi-Fi follow the ride. A coach's sessions and Send to Strava need a
/// Viro server and report as not set up here. `OwnAI` asks the rider's own AI, once they have connected one.
final class LocalSite: NSObject, WKURLSchemeHandler {
    private static let types = [
        "html": "text/html", "mjs": "text/javascript", "js": "text/javascript", "css": "text/css",
        "svg": "image/svg+xml", "webmanifest": "application/manifest+json", "woff2": "font/woff2",
        "json": "application/json", "md": "text/plain", "txt": "text/plain", "webp": "image/webp",
        "bin": "application/octet-stream", "jpg": "image/jpeg", "png": "image/png",
    ]
    private static let maxBody = 12_000_000
    private static let policy = "default-src viro:; connect-src viro:; img-src viro: data: blob:; "
        + "style-src viro: 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        + "form-action 'none'"

    private let root: URL
    private let store: RideStore?
    private let remote: PhoneRemote
    private let ai: OwnAI
    /// Questions to the rider's AI that are still open. Everything else is answered before start returns.
    private var open: [ObjectIdentifier: Task<Void, Never>] = [:]

    /// `root` is the folder holding index.html. A store that cannot open leaves preview rides working.
    init(root: URL, store: RideStore?, remote: PhoneRemote, ai: OwnAI) {
        self.root = root.resolvingSymlinksInPath()
        self.store = store
        self.remote = remote
        self.ai = ai
        super.init()
        remote.page = { [weak self] path in self?.file(path) }
    }

    /// `browser` opens the page where the rider signs in to ChatGPT, or is nil where that cannot work.
    @MainActor static func bundled(browser: ((URL) -> Void)?) -> LocalSite? {
        guard let root = Bundle.main.resourceURL?.appendingPathComponent("studio", isDirectory: true),
              FileManager.default.fileExists(atPath: root.appendingPathComponent("index.html").path) else {
            return nil
        }
        return LocalSite(root: root, store: try? RideStore.standard(), remote: .shared,
                         ai: .standard(browser: browser))
    }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let request = task.request
        guard let url = request.url, TrustedSite.builtIn.accepts(url) else {
            return task.didFailWithError(URLError(.badURL))
        }
        let method = request.httpMethod ?? "GET"
        if url.path == "/api/ai" || url.path.hasPrefix("/api/ai/") {
            let id = ObjectIdentifier(task)
            open[id] = Task { @MainActor [weak self, ai] in
                let (status, value) = await ai.answer(method, url.path, request.httpBody)
                // A task that the page has given up must not be answered any more.
                guard let self, self.open.removeValue(forKey: id) != nil else { return }
                self.finish(task, url, method, self.json(status, value))
            }
            return
        }
        finish(task, url, method, respond(method: method, path: url.path, body: request.httpBody))
    }

    private func finish(_ task: WKURLSchemeTask, _ url: URL, _ method: String, _ answer: (Int, String, Data)) {
        let (status, mime, body) = answer
        let api = url.path.hasPrefix("/api/")
        let text = mime.hasPrefix("text/") || mime == "application/json"
        let headers = [
            "Content-Type": mime + (text ? "; charset=utf-8" : ""),
            "Content-Length": String(body.count),
            "Cache-Control": api || status != 200 ? "no-store" : "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": Self.policy,
        ]
        guard let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1",
                                             headerFields: headers) else {
            return task.didFailWithError(URLError(.cannotParseResponse))
        }
        task.didReceive(response)
        if method != "HEAD" { task.didReceive(body) }
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {
        open.removeValue(forKey: ObjectIdentifier(task))
    }

    private func json(_ status: Int, _ value: Any) -> (Int, String, Data) {
        let data = (try? JSONSerialization.data(withJSONObject: value, options: .fragmentsAllowed)) ?? Data("null".utf8)
        return (status, "application/json", data)
    }

    func respond(method: String, path: String, body: Data?) -> (Int, String, Data) {
        switch method {
        case "GET", "HEAD": return get(path)
        case "POST": return post(path, body)
        default: return json(405, ["error": "Not allowed"])
        }
    }

    private func get(_ requested: String) -> (Int, String, Data) {
        var path = requested
        switch path {
        case "/api/agenda":
            var agenda = store?.agenda() ?? ["date": RideStore.day(Date()), "today": NSNull(), "upcoming": [Any](), "history": [Any]()]
            agenda["linked"] = false
            agenda["defaults"] = [String: Any]()
            agenda["remoteBase"] = NSNull()
            agenda["app"] = true
            return json(200, agenda)
        case "/api/live": return json(200, remote.live.read() ?? NSNull())
        case "/api/health": return json(200, ["app": "Viro", "ok": true])
        case "/api/strava/config": return json(200, ["ready": false])
        default: break
        }
        if path.hasPrefix("/api/ride/"), let ride = store?.ride(String(path.dropFirst(10))) { return json(200, ride) }
        if ["/", "/ride", "/remote"].contains(path) { path = "/index.html" }
        guard let (mime, data) = file(path) else { return json(404, ["error": "Not found"]) }
        return (200, mime, data)
    }

    /// One of the pages inside the app, or nil.
    private func file(_ path: String) -> (String, Data)? {
        let parts = path.split(separator: "/", omittingEmptySubsequences: false).dropFirst()
        guard !path.contains("\0"), !path.contains(".."), !path.contains("\\"), !parts.isEmpty,
              parts.allSatisfy({ !$0.isEmpty && !$0.hasPrefix(".") }) else { return nil }
        let file = root.appendingPathComponent(String(path.dropFirst())).resolvingSymlinksInPath()
        var folder: ObjCBool = false
        guard file.path.hasPrefix(root.path + "/"), let mime = Self.types[file.pathExtension],
              FileManager.default.fileExists(atPath: file.path, isDirectory: &folder), !folder.boolValue,
              let data = try? Data(contentsOf: file) else { return nil }
        return (mime, data)
    }

    private func post(_ path: String, _ body: Data?) -> (Int, String, Data) {
        guard let body, !body.isEmpty, body.count <= (path == "/api/ride" ? Self.maxBody : 8192) else {
            return json(413, ["error": "Invalid body length"])
        }
        guard let data = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
            return json(400, ["error": "Expected JSON object"])
        }
        do {
            switch path {
            case "/api/live": return json(200, try remote.live.pulse(data))
            case "/api/remote": return json(200, remote.open())
            case "/api/strava/token": return json(200, ["ok": false, "error": "not_set_up"])
            case "/api/strava/report": return json(200, ["ok": true])
            case "/api/ride", "/api/ride/delete", "/api/feedback":
                guard let store else { return json(400, ["error": "This device could not open its ride log."]) }
                if path == "/api/ride" {
                    let saved = try store.save(data)
                    remote.live.recorded(saved["id"] as? String)
                    return json(200, saved)
                }
                if path == "/api/ride/delete" { return json(200, try store.delete(data["id"])) }
                return json(200, try store.annotate(data["id"], data))
            default: return json(404, ["error": "Not found"])
            }
        } catch RideStore.Failure.invalid(let message) {
            return json(400, ["error": String(message.prefix(120))])
        } catch RideStore.Failure.malformed {
            return json(400, ["error": "Malformed ride"])
        } catch {
            return json(400, ["error": "This device could not save the ride. Check its free space."])
        }
    }
}
