import Foundation
import Darwin

/// A URL is chosen in native UI. Every later WebKit decision uses its *origin*, never a string prefix.
struct TrustedSite {
    let startURL: URL
    let host: String
    let port: Int

    var origin: String { "https://" + host + (port == 443 ? "" : ":\(port)") }

    init?(_ text: String) {
        let address = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard address.utf8.count <= 2048, address.lowercased().hasPrefix("https://"),
              !address.contains("\\"), !address.contains(where: \.isWhitespace),
              var parts = URLComponents(string: address, encodingInvalidCharacters: false),
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              let name = parts.host?.lowercased(), Self.validHost(name),
              (1...65535).contains(parts.port ?? 443) else { return nil }

        // Disallow alternate URL spellings that Foundation and the browser might interpret differently.
        let authority = address.dropFirst(8).prefix(while: { $0 != "/" }).lowercased()
        guard authority == name + (parts.port.map { ":\($0)" } ?? "") else { return nil }
        host = name
        port = parts.port ?? 443
        parts.scheme = "https"
        parts.host = name
        if port == 443 { parts.port = nil }
        if parts.path.isEmpty { parts.path = "/" }
        guard let url = parts.url else { return nil }
        startURL = url
    }

    private static func validHost(_ name: String) -> Bool {
        if name.hasPrefix("["), name.hasSuffix("]") {
            var address = in6_addr()
            let ip = String(name.dropFirst().dropLast())
            guard inet_pton(AF_INET6, ip, &address) == 1 else { return false }
            var buffer = [CChar](repeating: 0, count: Int(INET6_ADDRSTRLEN))
            return inet_ntop(AF_INET6, &address, &buffer, socklen_t(buffer.count)) != nil
                && String(cString: buffer) == ip
        }
        let labels = name.split(separator: ".", omittingEmptySubsequences: false)
        guard !name.isEmpty, name.utf8.count <= 253, labels.allSatisfy({ label in
            !label.isEmpty && label.count <= 63 && label.first != "-" && label.last != "-"
            && label.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") }
        }) else { return false }
        if let tail = labels.last, tail.allSatisfy(\.isNumber) || tail.hasPrefix("0x") {
            var address = in_addr()
            return labels.count == 4 && labels.allSatisfy { $0.count == 1 || $0.first != "0" }
                && inet_pton(AF_INET, name, &address) == 1
        }
        return true
    }

    func accepts(_ url: URL?) -> Bool {
        guard let url, url.user == nil, url.password == nil,
              url.scheme?.lowercased() == "https", let name = url.host?.lowercased(),
              name == host || "[\(name)]" == host else { return false }
        return (url.port ?? 443) == port
    }

    func accepts(scheme: String, host name: String, port reported: Int) -> Bool {
        let candidate = name.lowercased()
        return scheme == "https" && (host == candidate || host == "[\(candidate)]")
            && (reported == 0 ? 443 : reported) == port
    }

    func acceptsDownload(_ source: String) -> Bool {
        guard source.utf8.count <= 4096 else { return false }
        if source.hasPrefix("blob:") {
            let prefix = "blob:\(origin)/"
            return source.hasPrefix(prefix) && UUID(uuidString: String(source.dropFirst(prefix.count))) != nil
        }
        return accepts(URL(string: source, encodingInvalidCharacters: false))
    }

    /// Content rules run before subresource loading, including external scripts and redirects.
    /// WebKit also applies this to Blob.arrayBuffer(). Allow blobs created by this exact origin.
    /// The navigation delegate independently requires HTTPS for every document.
    func contentRules() throws -> String {
        let escaped = host.reduce(into: "") { result, character in
            if ".[]".contains(character) { result += "\\" }
            result.append(character)
        }
        let portPattern = port == 443 ? "(:443)?" : ":\(port)"
        let rules: [[String: Any]] = [
            ["trigger": ["url-filter": ".*"], "action": ["type": "block"]],
            ["trigger": ["url-filter": "^(blob:)?https://\(escaped)\(portPattern)/"],
             "action": ["type": "ignore-previous-rules"]],
            ["trigger": ["url-filter": ".*", "resource-type": ["document"], "load-context": ["child-frame"]],
             "action": ["type": "block"]]
        ]
        return String(decoding: try JSONSerialization.data(withJSONObject: rules), as: UTF8.self)
    }
}

struct RideFile {
    static let limit = 16 * 1024 * 1024
    let name: String
    let data: Data

    init?(message: [String: Any], site: TrustedSite) {
        guard let source = message["source"] as? String, site.acceptsDownload(source),
              let filename = message["name"] as? String, filename.utf8.count <= 128,
              !filename.contains(".."),
              filename.range(of: #"^[\p{L}0-9][\p{L}\p{M}0-9 _().-]*\.(fit|tcx|zwo)\z"#,
                             options: [.regularExpression, .caseInsensitive]) != nil,
              let base64 = message["data"] as? String, base64.utf8.count <= (Self.limit + 2) / 3 * 4,
              let bytes = Data(base64Encoded: base64), bytes.count <= Self.limit else { return nil }

        if filename.lowercased().hasSuffix(".fit") {
            guard bytes.count >= 14, bytes[0] == 12 || bytes[0] == 14,
                  bytes[8..<12].elementsEqual(".FIT".utf8) else { return nil }
        } else {
            let header = String(decoding: bytes.prefix(2048), as: UTF8.self)
            let root = filename.lowercased().hasSuffix(".zwo") ? "workout_file" : "TrainingCenterDatabase"
            guard header.range(of: #"^\x{FEFF}?\s*(<\?xml[^>]*\?>\s*)?<"# + root + #"(\s|>)"#,
                               options: .regularExpression) != nil else { return nil }
        }
        name = filename
        data = bytes
    }
}
