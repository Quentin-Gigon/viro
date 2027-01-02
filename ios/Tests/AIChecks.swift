// Offline check of OwnAI, the app's side of bridge/ai.py, against a pretend provider. The same cases as
// tests/test_ai.py. No key, no account; the only connection is the sign-in coming back to this Mac.
import Foundation

@MainActor
final class Provider {
    var asked: [(url: String, body: String, headers: [String: String])] = []
    var answers: [String: (Int, String)] = [:]
    var nonce = "", scope = OwnAI.scope, expires = 3600.0, turn = 0

    func send(_ request: URLRequest) async throws -> (Int, Data) {
        let url = request.url!.absoluteString
        asked.append((url, String(decoding: request.httpBody ?? Data(), as: UTF8.self), request.allHTTPHeaderFields ?? [:]))
        await Task.yield()
        if let answer = answers.first(where: { url.hasSuffix($0.key) })?.value { return (answer.0, Data(answer.1.utf8)) }
        func json(_ value: Any) -> (Int, Data) { (200, try! JSONSerialization.data(withJSONObject: value)) }
        switch url {
        case _ where url.hasSuffix("/models"):
            return json(["models": [["slug": "hidden", "visibility": "hide"], ["slug": "gpt-plan", "visibility": "list"]]])
        case _ where url.hasSuffix("/messages"):
            return json(["stop_reason": "end_turn", "content": [["type": "text", "text": "{}"]]] as [String: Any])
        case _ where url.hasSuffix("/responses"):
            return (200, Data(("event: x\r\ndata: {\"type\":\"response.output_text.delta\",\"delta\":\"{\\\"é\\\":\"}\r\n\r\n"
                + "data: {\"type\":\"response.output_text.delta\",\"delta\":\"1}\"}\n\ndata: {\"type\":\"response.completed\"}\n\n").utf8))
        case _ where url.hasSuffix("/openid-configuration"): return json(["revocation_endpoint": OwnAI.issuer + "/revoke"])
        case OwnAI.issuer + "/revoke": return (200, Data())
        case OwnAI.token:
            turn += 1
            let who: [String: Any] = ["iss": OwnAI.issuer, "aud": "oaiapp_1", "exp": Date().timeIntervalSince1970 + 600,
                                      "sub": "u1", "nonce": nonce, "email": "rider@example.org"]
            let part = try! JSONSerialization.data(withJSONObject: who).base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
            return json(["access_token": "access-\(turn)", "refresh_token": "refresh-\(turn)", "id_token": "x.\(part).x",
                         "scope": scope, "expires_in": expires] as [String: Any])
        default: fatalError("Unexpected address " + url)
        }
    }
}

@main @MainActor
struct AIChecks {
    static let key = "sk-test-" + String(repeating: "k", count: 30)
    static let provider = Provider()
    static var opened: [URL] = []
    static let file = FileManager.default.temporaryDirectory.appendingPathComponent("viro-ai-check-\(UUID().uuidString)/ai.json")
    static let ai = OwnAI(file: file, browser: { opened.append($0) }, send: { try await provider.send($0) })

    static func check(_ ok: Bool, _ why: String) {
        if !ok { print("AI check failed:", why); try? FileManager.default.removeItem(at: file.deletingLastPathComponent()); exit(1) }
    }
    static func post(_ path: String, _ body: [String: Any] = [:]) async -> (status: Int, body: [String: Any]) {
        await ai.answer("POST", "/api/ai/" + path, try! JSONSerialization.data(withJSONObject: body))
    }
    static func ask() async -> (status: Int, body: [String: Any]) {
        await post("ask", ["instructions": "Coach.", "input": "45 minutes", "schema": ["type": "object"]])
    }
    static func connected() -> String? { ai.status()["provider"] as? String }

    /// Starts a sign-in and does what the browser does after it.
    @discardableResult
    static func signIn(_ changes: [String: String] = [:]) async -> (sent: [String: String], status: Int, page: String) {
        let before = opened.count
        check(await post("signin").body["waiting"] as? Bool == true, "the sign-in did not start")
        for _ in 0..<100 where opened.count == before { try? await Task.sleep(nanoseconds: 20_000_000) }
        check(opened.count == before + 1, "the browser did not open")
        let sent = Dictionary(uniqueKeysWithValues: URLComponents(url: opened.last!, resolvingAgainstBaseURL: false)!.queryItems!.map { ($0.name, $0.value!) })
        provider.nonce = changes["nonce"] ?? sent["nonce"]!
        var back = URLComponents(string: sent["redirect_uri"]!)!
        check(back.host == "127.0.0.1" && back.path == "/auth/callback" && (back.port ?? 0) > 0, "a wrong way back")
        let query = ["code": "c1", "state": sent["state"]!, "client_id": "oaiapp_1"].merging(changes) { $1 }
        back.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
        let (data, response) = try! await URLSession(configuration: .ephemeral).data(from: back.url!)
        return (sent, (response as! HTTPURLResponse).statusCode, String(decoding: data, as: UTF8.self))
    }

    static func main() async {
        // Keys
        for (name, header) in [("claude", "x-api-key"), ("openai", "Authorization")] {
            let reply = await post("key", ["provider": name, "key": " \(key)\n"])
            check(reply.status == 200 && connected() == name, "a key was not accepted")
            check(provider.asked.last!.headers[header]!.contains(key), "the key was not checked")
            check(!"\(reply.body)".contains(key), "the key came back to the page")
        }
        let rights = try! FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as! Int
        check(rights == 0o600, "others can read the key")
        provider.answers["/models"] = (401, "{}")
        check((await post("key", ["provider": "claude", "key": String(repeating: "x", count: 40)]).body["error"] as? String)?.contains("did not accept the API key") == true, "a wrong key")
        check(connected() == "openai", "a wrong key replaced a good one")
        provider.answers = [:]
        check(await post("key", ["provider": "claude", "key": "a b c d e f g h i j k l m"]).status == 400, "a key with spaces")
        check(await post("ask", ["instructions": "", "input": String(repeating: "x", count: 40000), "schema": [String: Any]()]).status == 413, "an endless question")

        // Claude
        _ = await post("key", ["provider": "claude", "key": key])
        check(await ask().body["text"] as? String == "{}", "Claude's answer")
        check(provider.asked.last!.body.contains("\"json_schema\""), "Claude was not given the schema")
        for (answer, says) in [((200, #"{"stop_reason":"refusal","content":[]}"#), "did not want"),
                               ((200, #"{"stop_reason":"max_tokens","content":[{"type":"text","text":"{"}]}"#), "no complete answer"),
                               ((400, #"{"error":{"message":"Your credit balance is too low"}}"#), "no credit"),
                               ((529, "{}"), "not available")] {
            provider.answers["/messages"] = answer
            check((await ask().body["error"] as? String)?.contains(says) == true, "Claude: " + says)
        }
        provider.answers = [:]
        check(await post("forget").body["told"] as? Bool == true && connected() == nil, "disconnecting")
        check(!(try! String(contentsOf: file, encoding: .utf8)).contains(key), "the key was kept")
        check(await ask().body["error"] as? String == "Connect your AI first.", "asked without an AI")

        // ChatGPT
        let first = await signIn()
        check(first.page.contains("connected to ChatGPT") && ai.status()["via"] as? String == "plan", "signing in")
        check(first.sent["client_id"] == "dynamic_agent_client" && first.sent["agent_name_hint"] == "Viro", "the first registration")
        check(ai.status()["waiting"] as? Bool == false, "still waiting after the sign-in")
        check(await ask().body["text"] as? String == "{\"é\":1}", "ChatGPT's answer")
        check(provider.asked.last!.headers["Authorization"] == "Bearer access-1" && provider.asked.last!.body.contains("gpt-plan"), "ChatGPT's request")
        provider.answers["/responses"] = (200, "data: {\"type\":\"response.output_text.delta\",\"delta\":\"{}\"}\n\n")
        check((await ask().body["error"] as? String)?.contains("no complete answer") == true, "half an answer counted")
        provider.answers["/responses"] = (429, #"{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}"#)
        check((await ask().body["error"] as? String)?.contains("settings/usage") == true, "a used-up plan")
        provider.answers = [:]
        check(await post("forget").body["told"] as? Bool == true && provider.asked.last!.body.contains("refresh-1"), "OpenAI was not told")

        provider.expires = 60
        let again = await signIn()
        check(again.sent["client_id"] == "oaiapp_1" && again.sent["ext_agent_host_id"] == first.sent["ext_agent_host_id"]
              && again.sent["agent_name_hint"] == nil, "a second registration")
        provider.expires = 3600
        let count = provider.asked.count
        async let a = ask(), b = ask(), c = ask()
        let all = await [a, b, c]
        check(all.allSatisfy { $0.status == 200 }, "asking at the same time")
        check(provider.asked[count...].filter { $0.url == OwnAI.token }.count == 1, "the token was renewed more than once")

        // A token that has run out, trouble at OpenAI, and a sign-in that has ended.
        _ = await post("forget")
        provider.expires = 60
        await signIn()
        provider.answers["/oauth/token"] = (503, "")
        check((await ask().body["error"] as? String)?.contains("not available") == true && connected() == "openai", "trouble signed the rider out")
        provider.answers["/oauth/token"] = (400, #"{"error":"invalid_grant"}"#)
        check((await ask().body["error"] as? String)?.contains("sign-in has ended") == true && connected() == nil, "an ended sign-in")
        provider.answers = [:]

        let forged = await signIn(["state": "forged"])
        check(forged.status == 404 && ai.status()["waiting"] as? Bool == true, "a forged answer ended the sign-in")
        for (changes, scope, says) in [(["error": "access_denied"], OwnAI.scope, "not allowed"), (["nonce": "other"], OwnAI.scope, "could not be checked"),
                                       (["client_id": "oaiapp_2"], OwnAI.scope, "another account"), ([:], "openid", "not allowed to use")] {
            provider.scope = scope
            await signIn(changes)
            check((ai.status()["problem"] as? String)?.contains(says) == true && connected() == nil, "a sign-in that cannot be trusted: " + says)
        }
        _ = await post("signin")
        check(await post("stop").body["waiting"] as? Bool == false, "cancelling")
        check(OwnAI(file: file).status()["signIn"] as? Bool == false, "a sign-in offered without a browser")
        try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
        print("PASS  The rider's own AI inside the app: keys, signing in with ChatGPT, renewing, refusals, disconnecting")
    }
}
