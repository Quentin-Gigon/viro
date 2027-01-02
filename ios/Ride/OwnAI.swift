import CryptoKit
import Foundation
import Network
import Security

/// The rider's own AI as a coach, for the copy of Viro inside the app. It follows `bridge/ai.py`: the page sends a
/// question, and this adds the rider's key or sign-in and asks the provider. The page never sees either.
/// They are in one file in the app's own folder, left out of backups.
@MainActor
final class OwnAI {
    struct Trouble: Error { let text: String; init(_ text: String) { self.text = text } }
    typealias Send = (URLRequest) async throws -> (Int, Data)

    static let claude = "https://api.anthropic.com/v1"
    static let claudeModel = "claude-opus-5-5"
    static let openAI = "https://api.openai.com/v1"
    static let openAIModel = "gpt-6.1-sol"
    static let authorize = "https://auth.openai.com/api/accounts/authorize"
    static let token = "https://auth.openai.com/api/accounts/oauth/token"
    static let issuer = "https://auth.openai.com"
    static let plan = "chatgpt.tokens.use.direct"
    static let scope = "openid profile email offline_access resource.invoke " + plan
    static let maxAsk = 32768
    private static let signInSeconds = 300.0

    /// What ai.json holds. `host`, `client` and `subject` outlive a disconnect: OpenAI wants one lasting id for each
    /// computer and each registered account.
    struct Kept: Codable {
        var host = "urn:uuid:" + UUID().uuidString.lowercased()
        var client: String?
        var subject: String?
        var provider: String?
        var via: String?
        var key: String?
        var email: String?
        var model: String?
        var access: String?
        var refresh: String?
        var expires: Double?
        /// The same, without the connection.
        var apart: Kept { Kept(host: host, client: client, subject: subject) }
    }
    private struct Attempt {
        let state = OwnAI.random(24), nonce = OwnAI.random(24), verifier = OwnAI.random(48)
        let client: String?
        var back = ""
    }

    private let file: URL?
    private let send: Send
    /// Opens the browser for a sign-in. Without one (iPhone and iPad) only keys work.
    private let browser: ((URL) -> Void)?
    private var attempt: Attempt?
    private var listener: NWListener?
    private var problem = ""
    private var renewal: Task<String, Error>?

    init(file: URL?, browser: ((URL) -> Void)? = nil, send: @escaping Send = OwnAI.network) {
        self.file = file
        self.browser = browser
        self.send = send
    }

    static func standard(browser: ((URL) -> Void)?) -> OwnAI {
        let base = try? FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                appropriateFor: nil, create: true)
        return OwnAI(file: base?.appendingPathComponent("Viro/ai.json"), browser: browser)
    }

    // MARK: What the page asks

    /// The answer to one /api/ai request.
    func answer(_ method: String, _ path: String, _ body: Data?) async -> (Int, [String: Any]) {
        if method == "GET" || method == "HEAD" { return path == "/api/ai" ? (200, status()) : (404, ["error": "Not found"]) }
        guard method == "POST" else { return (405, ["error": "Not allowed"]) }
        guard let body, !body.isEmpty, body.count <= (path == "/api/ai/ask" ? Self.maxAsk : 8192) else {
            return (413, ["error": "Invalid body length"])
        }
        guard let data = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
            return (400, ["error": "Expected JSON object"])
        }
        do {
            switch path {
            case "/api/ai/key": try await useKey(data["provider"] as? String, data["key"] as? String)
            case "/api/ai/signin": try signIn()
            case "/api/ai/stop": stop()
            case "/api/ai/forget":
                let told = await forget()
                return (200, status().merging(["told": told]) { $1 })
            case "/api/ai/ask": return (200, ["text": try await ask(data)])
            default: return (404, ["error": "Not found"])
            }
            return (200, status())
        } catch let trouble as Trouble {
            return (400, ["error": trouble.text])
        } catch {
            return (400, ["error": "This device could not save the connection. Check its free space."])
        }
    }

    func status() -> [String: Any] {
        let kept = load()
        return ["provider": kept.provider ?? NSNull(), "via": kept.via ?? NSNull(), "account": kept.email ?? "",
                "signIn": browser != nil, "waiting": attempt != nil, "problem": problem]
    }

    // MARK: What is kept

    private func load() -> Kept {
        guard let file, let data = try? Data(contentsOf: file),
              let kept = try? JSONDecoder().decode(Kept.self, from: data) else { return Kept() }
        return kept
    }

    private func save(_ kept: Kept) throws {
        guard var file else { throw Trouble("This device could not save the connection.") }
        let files = FileManager.default
        try files.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true,
                                  attributes: [.posixPermissions: 0o700])
        // Private from the first byte: the new file gets its rights before anything is in it.
        let new = file.appendingPathExtension("new")
        try? files.removeItem(at: new)
        guard files.createFile(atPath: new.path, contents: nil, attributes: [.posixPermissions: 0o600]) else {
            throw CocoaError(.fileWriteUnknown)
        }
        let handle = try FileHandle(forWritingTo: new)
        try handle.write(contentsOf: JSONEncoder().encode(kept))
        try handle.close()
        guard rename(new.path, file.path) == 0 else { throw CocoaError(.fileWriteUnknown) }
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? file.setResourceValues(values)
    }

    // MARK: Connecting

    private func useKey(_ provider: String?, _ text: String?) async throws {
        guard let provider, ["claude", "openai"].contains(provider) else { throw Trouble("Choose Claude or ChatGPT.") }
        let key = (text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard (20...400).contains(key.utf8.count), key.utf8.allSatisfy({ (0x21...0x7e).contains($0) }) else {
            throw Trouble("That does not look like an API key. Copy the whole key.")
        }
        let headers = provider == "claude" ? Self.claudeHeaders(key) : ["Authorization": "Bearer " + key]
        let base = provider == "claude" ? Self.claude : Self.openAI
        let (code, data) = try await get(base + "/models", headers)
        guard code == 200 else { throw Self.refused(code, data) }
        _ = await forget()
        var kept = load()
        kept.provider = provider
        kept.via = "key"
        kept.key = key
        try save(kept)
    }

    private func signIn() throws {
        guard let browser else { throw Trouble("Signing in works in the Mac app. Here you can use an API key.") }
        stop()
        problem = ""
        let kept = load()
        try save(kept) // the host id must be the same next time
        var next = Attempt(client: kept.client)
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any)
        guard let listener = try? NWListener(using: parameters) else { throw Trouble("The sign-in could not start. Try again.") }
        self.listener = listener
        attempt = next
        listener.newConnectionHandler = { [weak self] connection in
            MainActor.assumeIsolated { self?.receive(connection, Data()) }
        }
        listener.stateUpdateHandler = { [weak self, weak listener] state in
            MainActor.assumeIsolated {
                guard let self, let listener, self.listener === listener else { return }
                switch state {
                case .ready:
                    next.back = "http://127.0.0.1:\(listener.port?.rawValue ?? 0)/auth/callback"
                    self.attempt = next
                    browser(Self.address(next, host: kept.host))
                case .failed:
                    self.stop()
                    self.problem = "The sign-in could not start. Try again."
                default: break
                }
            }
        }
        listener.start(queue: .main)
        let state = next.state
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(Self.signInSeconds * 1e9))
            if self?.attempt?.state == state { self?.stop() }
        }
    }

    private static func address(_ attempt: Attempt, host: String) -> URL {
        let challenge = base64(Data(SHA256.hash(data: Data(attempt.verifier.utf8))))
        var query = ["client_id": attempt.client ?? "dynamic_agent_client", "ext_agent_host_id": host,
                     "response_type": "code", "redirect_uri": attempt.back, "scope": scope, "resource": openAI,
                     "state": attempt.state, "nonce": attempt.nonce, "code_challenge": challenge,
                     "code_challenge_method": "S256"]
        if attempt.client == nil { query["agent_name_hint"] = "Viro" }
        return URL(string: authorize + "?" + form(query))!
    }

    private func stop() {
        listener?.cancel()
        listener = nil
        attempt = nil
    }

    /// The browser comes back from OpenAI to this device, and nowhere else.
    private func receive(_ connection: NWConnection, _ before: Data) {
        if before.isEmpty { connection.start(queue: .main) }
        connection.receive(minimumIncompleteLength: 1, maximumLength: 16384) { [weak self] data, _, ended, error in
            MainActor.assumeIsolated {
                guard let self else { return connection.cancel() }
                let all = before + (data ?? Data())
                guard let end = all.range(of: Data("\r\n".utf8)) else {
                    if ended || error != nil || all.isEmpty || all.count > 16384 { return connection.cancel() }
                    return self.receive(connection, all)
                }
                let first = String(decoding: all[..<end.lowerBound], as: UTF8.self).split(separator: " ")
                Task { @MainActor in
                    let text = first.count == 3 && first[0] == "GET" ? await self.cameBack(String(first[1])) : nil
                    Self.show(text, on: connection)
                }
            }
        }
    }

    private static func show(_ text: String?, on connection: NWConnection) {
        let page = "<!doctype html><meta charset=\"utf-8\"><title>Viro</title><body style=\"font:18px system-ui;"
            + "margin:15vh auto;max-width:30em;padding:0 1em\"><h1>Viro</h1><p>\(text ?? "Not found")"
        let head = "HTTP/1.1 \(text == nil ? "404 Not Found" : "200 OK")\r\nContent-Type: text/html; charset=utf-8\r\n"
            + "Content-Length: \(page.utf8.count)\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n"
        connection.send(content: Data((head + page).utf8), contentContext: .finalMessage, isComplete: true,
                        completion: .contentProcessed { _ in connection.cancel() })
    }

    /// Returns what to tell the rider in the browser, or nil if this is not the answer Viro waits for.
    private func cameBack(_ target: String) async -> String? {
        guard let attempt, let parts = URLComponents(string: "http://127.0.0.1" + target), parts.path == "/auth/callback" else { return nil }
        let query = Dictionary((parts.queryItems ?? []).map { ($0.name, $0.value ?? "") }) { first, _ in first }
        guard query["state"] == attempt.state else { return nil }
        // One answer only. The rider still sees that Viro waits until it has been checked.
        listener?.newConnectionHandler = { $0.cancel() }
        let result: String
        do {
            try await finish(attempt, query)
            result = "Viro is connected to ChatGPT. You can close this page and go back to Viro."
        } catch {
            result = (error as? Trouble)?.text ?? "This device could not save the connection. Check its free space."
            if self.attempt?.state == attempt.state { problem = result }
        }
        if self.attempt?.state == attempt.state {
            self.attempt = nil
            listener?.cancel()
            listener = nil
        }
        return result
    }

    private func finish(_ attempt: Attempt, _ query: [String: String]) async throws {
        if !(query["error"] ?? "").isEmpty { throw Trouble("ChatGPT was not connected, because the sign-in was not allowed.") }
        let issued = query["client_id"].flatMap { $0.isEmpty ? nil : $0 } ?? attempt.client
        guard let client = issued, client != "dynamic_agent_client" else {
            throw Trouble("ChatGPT did not finish the sign-in. Try again.")
        }
        guard attempt.client == nil || attempt.client == client else {
            throw Trouble("ChatGPT answered for another account. Try again.")
        }
        let (code, data) = try await post(Self.token, form: [
            "grant_type": "authorization_code", "client_id": client, "code": query["code"] ?? "",
            "code_verifier": attempt.verifier, "redirect_uri": attempt.back, "resource": Self.openAI,
        ])
        guard code == 200 else { throw Trouble("ChatGPT did not finish the sign-in. Try again.") }
        let answer = Self.object(data)
        // The ID token comes straight from OpenAI over TLS, which OpenID Connect accepts in place of a signature
        // check (Core 3.1.3.7, point 6).
        let who = Self.claims(answer["id_token"] as? String ?? "")
        let audience = who["aud"] as? [String] ?? [who["aud"] as? String ?? ""]
        guard who["iss"] as? String == Self.issuer, audience.contains(client), who["nonce"] as? String == attempt.nonce,
              (who["exp"] as? Double ?? 0) > Date().timeIntervalSince1970,
              let subject = who["sub"] as? String, !subject.isEmpty, let access = answer["access_token"] as? String else {
            throw Trouble("ChatGPT’s answer could not be checked. Try again.")
        }
        guard (answer["scope"] as? String ?? "").split(separator: " ").contains(Substring(Self.plan)) else {
            throw Trouble("Viro was not allowed to use your ChatGPT plan. Sign in again and allow it, or use an API key.")
        }
        let (_, list) = try await get(Self.openAI + "/models", ["Authorization": "Bearer " + access])
        let models = Self.object(list)["models"] as? [[String: Any]] ?? []
        guard self.attempt?.state == attempt.state else { throw Trouble("This sign-in was replaced by a newer one.") }
        var kept = load().apart
        kept.client = client
        kept.subject = subject
        kept.provider = "openai"
        kept.via = "plan"
        kept.email = String((who["email"] as? String ?? "").prefix(200))
        kept.model = models.first { $0["visibility"] as? String == "list" && $0["slug"] is String }?["slug"] as? String ?? Self.openAIModel
        Self.take(answer, into: &kept)
        try save(kept)
    }

    private static func take(_ answer: [String: Any], into kept: inout Kept) {
        kept.access = answer["access_token"] as? String
        kept.refresh = answer["refresh_token"] as? String ?? kept.refresh
        kept.expires = Date().timeIntervalSince1970 + (answer["expires_in"] as? Double ?? 3600)
    }

    /// Returns false if OpenAI could not be told that the sign-in is over.
    private func forget() async -> Bool {
        stop()
        problem = ""
        let kept = load()
        try? save(kept.apart)
        guard let refresh = kept.refresh else { return true }
        guard let (_, found) = try? await get(Self.issuer + "/.well-known/openid-configuration", [:]),
              let end = Self.object(found)["revocation_endpoint"] as? String, end.hasPrefix(Self.issuer + "/"),
              let (code, _) = try? await post(end, form: ["token": refresh, "token_type_hint": "refresh_token",
                                                          "client_id": kept.client ?? ""]) else { return false }
        return code == 200
    }

    // MARK: Asking

    private func ask(_ data: [String: Any]) async throws -> String {
        guard let instructions = data["instructions"] as? String, let input = data["input"] as? String,
              let schema = data["schema"] as? [String: Any],
              !input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw Trouble("Nothing to ask.") }
        let kept = load()
        switch kept.provider {
        case "claude":
            let (code, answer) = try await post(Self.claude + "/messages", Self.claudeHeaders(kept.key ?? ""), json: [
                "model": Self.claudeModel, "max_tokens": 16000, "fallbacks": "default", "system": instructions,
                "messages": [["role": "user", "content": input]],
                "output_config": ["effort": "low", "format": ["type": "json_schema", "schema": schema] as [String: Any]] as [String: Any],
            ])
            guard code == 200 else { throw Self.refused(code, answer) }
            return try Self.claudeText(answer)
        case "openai":
            let plan = kept.via == "plan"
            let key = plan ? try await access() : kept.key ?? ""
            let (code, answer) = try await post(Self.openAI + "/responses", ["Authorization": "Bearer " + key], json: [
                "model": kept.model ?? Self.openAIModel, "instructions": instructions,
                "input": [["role": "user", "content": input]],
                "text": ["format": ["type": "json_schema", "name": "ride", "strict": true, "schema": schema] as [String: Any]],
                "store": false, "stream": true,
            ])
            guard code == 200 else { throw Self.refused(code, answer, plan: plan) }
            return try Self.openAIText(answer, plan: plan)
        default: throw Trouble("Connect your AI first.")
        }
    }

    /// A ChatGPT token that is still good. One at a time: every renewal makes the one before it useless.
    private func access() async throws -> String {
        if let renewal { return try await renewal.value }
        let kept = load()
        if let access = kept.access, (kept.expires ?? 0) - Date().timeIntervalSince1970 > 120 { return access }
        let task = Task { try await renew(kept) }
        renewal = task
        defer { renewal = nil }
        return try await task.value
    }

    private func renew(_ kept: Kept) async throws -> String {
        let (code, data) = try await post(Self.token, form: [
            "grant_type": "refresh_token", "client_id": kept.client ?? "", "refresh_token": kept.refresh ?? "",
            "resource": Self.openAI,
        ])
        // The rider may have disconnected or changed the AI meanwhile.
        guard load().refresh == kept.refresh else { throw Trouble("Connect your AI first.") }
        let answer = Self.object(data)
        guard code == 200, let access = answer["access_token"] as? String else {
            guard (400..<500).contains(code), code != 429 else { throw Self.refused(code, data, plan: true) }
            try save(kept.apart)
            throw Trouble("Your ChatGPT sign-in has ended. Connect ChatGPT again.")
        }
        var next = kept
        Self.take(answer, into: &next)
        try save(next)
        return access
    }

    private static func claudeHeaders(_ key: String) -> [String: String] {
        ["x-api-key": key, "anthropic-version": "2026-10-21", "anthropic-beta": "server-side-fallback-2026-07-01"]
    }

    private static func claudeText(_ data: Data) throws -> String {
        let answer = object(data), reason = answer["stop_reason"] as? String
        if reason == "refusal" { throw Trouble("Your AI did not want to answer that. Try to say it another way.") }
        let text = (answer["content"] as? [[String: Any]] ?? []).filter { $0["type"] as? String == "text" }
            .compactMap { $0["text"] as? String }.joined()
        guard reason == "end_turn", !text.isEmpty else { throw Trouble("Your AI sent no complete answer. Try again.") }
        return text
    }

    /// Puts the streamed answer together. It only counts once response.completed has come.
    private static func openAIText(_ data: Data, plan: Bool) throws -> String {
        var text = "", done = false
        for line in data.split(whereSeparator: { $0 == 10 || $0 == 13 }) where line.starts(with: Data("data:".utf8)) {
            let event = object(Data(line.dropFirst(5)))
            switch event["type"] as? String {
            case "response.output_text.delta": text += event["delta"] as? String ?? ""
            case "response.completed": done = true
            case "response.failed":
                let error = (event["response"] as? [String: Any])?["error"] ?? NSNull()
                throw refused(0, (try? JSONSerialization.data(withJSONObject: ["error": error])) ?? Data(), plan: plan)
            default: break
            }
        }
        guard done, !text.isEmpty else { throw Trouble("Your AI sent no complete answer. Try again.") }
        return text
    }

    private static func refused(_ status: Int, _ data: Data, plan: Bool = false) -> Trouble {
        let error = object(data)["error"] as? [String: Any]
        let code = error?["code"] as? String ?? error?["type"] as? String ?? ""
        if plan, code == "subscription_sharing_usage_limit_exceeded" {
            return Trouble("Your ChatGPT plan has no usage left for Viro right now. See chatgpt.com/settings/usage.")
        }
        if plan, code == "subscription_sharing_user_not_eligible" {
            return Trouble("This ChatGPT plan cannot be used in other apps. You can use an API key instead.")
        }
        if status == 401 || status == 403 {
            return Trouble(plan ? "ChatGPT did not accept the sign-in. Disconnect and sign in again."
                                : "Your AI did not accept the API key. Check it, or make a new one.")
        }
        if status == 402 || code == "insufficient_quota" || String(decoding: data.prefix(2000), as: UTF8.self).lowercased().contains("credit") {
            return Trouble("Your AI account has no credit left. Add some on the provider’s website.")
        }
        if status == 429 { return Trouble("Your AI is getting too many requests. Wait a minute and try again.") }
        if status >= 500 { return Trouble("Your AI is not available right now. Try again in a few minutes.") }
        return Trouble("Your AI refused the request (error \(status != 0 ? String(status) : code.isEmpty ? "unknown" : code)).")
    }

    // MARK: Over the network

    nonisolated private static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpAdditionalHeaders = ["User-Agent": "Viro"]
        config.httpShouldSetCookies = false
        config.urlCache = nil
        return URLSession(configuration: config)
    }()
    nonisolated static let network: Send = { request in
        let (data, response) = try await session.data(for: request)
        return ((response as? HTTPURLResponse)?.statusCode ?? 0, data)
    }

    private func reach(_ request: URLRequest) async throws -> (Int, Data) {
        do { return try await send(request) } catch {
            throw Trouble("Your AI could not be reached. Check the internet connection.")
        }
    }
    private func get(_ address: String, _ headers: [String: String]) async throws -> (Int, Data) {
        var request = URLRequest(url: URL(string: address)!, timeoutInterval: 20)
        headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }
        return try await reach(request)
    }
    private func post(_ address: String, form: [String: String]) async throws -> (Int, Data) {
        guard let url = URL(string: address) else { return (0, Data()) }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.httpMethod = "POST"
        request.httpBody = Data(Self.form(form).utf8)
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        return try await reach(request)
    }
    private func post(_ address: String, _ headers: [String: String], json: [String: Any]) async throws -> (Int, Data) {
        var request = URLRequest(url: URL(string: address)!, timeoutInterval: 90)
        request.httpMethod = "POST"
        request.httpBody = try JSONSerialization.data(withJSONObject: json)
        headers.forEach { request.setValue($1, forHTTPHeaderField: $0) }
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        return try await reach(request)
    }

    // MARK: Small things

    private static func object(_ data: Data) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }
    private static func form(_ values: [String: String]) -> String {
        let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        return values.sorted { $0.key < $1.key }
            .map { $0.key + "=" + ($0.value.addingPercentEncoding(withAllowedCharacters: plain) ?? "") }.joined(separator: "&")
    }
    nonisolated private static func base64(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
    nonisolated private static func random(_ count: Int) -> String {
        var bytes = [UInt8](repeating: 0, count: count)
        precondition(SecRandomCopyBytes(kSecRandomDefault, count, &bytes) == errSecSuccess)
        return base64(Data(bytes))
    }
    private static func claims(_ token: String) -> [String: Any] {
        let parts = token.split(separator: ".")
        guard parts.count == 3 else { return [:] }
        var text = parts[1].replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while text.count % 4 != 0 { text += "=" }
        return object(Data(base64Encoded: text) ?? Data())
    }
}
