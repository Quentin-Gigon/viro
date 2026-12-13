// Lightweight menu-bar host for a local Sihl Ride checkout. No scheduler or login item.
import AppKit
import Foundation

@main
struct Main {
    static func main() {
        let host = Host()
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        app.delegate = host
        app.run()
        withExtendedLifetime(host) {}
    }
}

final class Host: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private var item: NSStatusItem!
    private let menu = NSMenu()
    private var child: Process?
    private var log: FileHandle?
    private var message = "Starting…"
    private let manager = FileManager.default
    private let home = FileManager.default.homeDirectoryForCurrentUser
    private lazy var data = home.appendingPathComponent("Library/Application Support/SihlRide")
    private lazy var file = data.appendingPathComponent("private.json")
    private lazy var rider = home.appendingPathComponent("Applications/Sihl Rider.app")
    private var hasRider: Bool {
        guard address.scheme == "https", let bundle = Bundle(url: rider),
              bundle.bundleIdentifier == "org.sihlride.rider" else { return false }
        return bundle.object(forInfoDictionaryKey: "SihlPersonalURL") as? String == address.absoluteString
    }
    private var folder: URL {
        URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "SihlFolder") as? String ?? "")
    }
    private var address: URL {
        let fallback = URL(string: "http://localhost:8791/")!
        guard let bytes = try? Data(contentsOf: file),
              let settings = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
              let host = settings["domain"] as? String, host.range(of: #"^[a-z0-9.-]+\.ts\.net:[0-9]+$"#, options: .regularExpression) != nil,
              let destination = URL(string: "https://" + host + "/") else { return fallback }
        return destination
    }
    func applicationDidFinishLaunching(_ note: Notification) {
        self.item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        self.item.button?.image = NSImage(systemSymbolName: "bicycle", accessibilityDescription: "Sihl Ride")
        self.item.button?.toolTip = "Sihl Ride"
        self.item.menu = menu
        menu.delegate = self
        start()
    }
    func applicationWillTerminate(_ note: Notification) {
        if child?.isRunning == true { child?.terminate() }
        try? log?.close()
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if child?.isRunning != true { start() }
        showRide()
        return false
    }
    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        func add(_ title: String, _ selector: Selector? = nil) {
            let row = NSMenuItem(title: title, action: selector, keyEquivalent: "")
            row.target = self
            menu.addItem(row)
        }
        add("Sihl Ride · " + message)
        menu.addItem(.separator())
        if child?.isRunning != true { add("Start server", #selector(start)) }
        if hasRider {
            add("Open Sihl Rider", #selector(showRide))
            add("Open in browser", #selector(showWeb))
        } else {
            add("Open ride", #selector(showRide))
        }
        add("Copy ride link", #selector(copyLink))
        if address.scheme == "https" { add("Copy phone remote link", #selector(copyRemote)) }
        add("Open project", #selector(showProject))
        add("Show server log", #selector(showLog))
        menu.addItem(.separator())
        add("Quit Sihl Ride…", #selector(quit))
    }
    @objc func start() {
        if child?.isRunning == true { return }
        let python = ["/opt/homebrew/bin/python3.13","/usr/local/bin/python3.13","/opt/homebrew/bin/python3","/usr/local/bin/python3","/usr/bin/python3"]
            .first(where: { manager.isExecutableFile(atPath: $0) })
        guard let python else { message = "Python 3.9+ required"; return }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.currentDirectoryURL = folder
        var args = ["bridge/server.py"]
        if manager.fileExists(atPath:file.path) { args += ["--config",file.path] }
        process.arguments = args
        do {
            try manager.createDirectory(at:data,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            let url = data.appendingPathComponent("server.log")
            if !manager.fileExists(atPath:url.path) {
                manager.createFile(atPath:url.path,contents:nil,attributes:[.posixPermissions:0o600])
            }
            try? log?.close()
            log = try FileHandle(forWritingTo:url)
            try log?.seekToEnd()
            process.standardOutput = log
            process.standardError = log
            process.terminationHandler = { [weak self] stopped in
                DispatchQueue.main.async {
                    if self?.child === stopped { self?.message = "Stopped · check log" }
                }
            }
            try process.run()
            child = process
            message = address.scheme == "https" ? "Private server" : "Local server"
        } catch { message = "Could not start" }
    }
    private func copy(_ url: URL) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(url.absoluteString,forType:.string)
    }
    @objc func copyLink() { copy(address) }
    @objc func copyRemote() { copy(address.appendingPathComponent("remote")) }
    @objc func showProject() { NSWorkspace.shared.open(folder) }
    @objc func showLog() { NSWorkspace.shared.open(data.appendingPathComponent("server.log")) }
    @objc func showRide() {
        if hasRider {
            NSWorkspace.shared.openApplication(at:rider, configuration:NSWorkspace.OpenConfiguration()) { [weak self] _, error in
                if error != nil { DispatchQueue.main.async { self?.showWeb() } }
            }
        } else { showWeb() }
    }
    @objc func showWeb() {
        if let browser = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.google.Chrome") ??
                         NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.microsoft.edgemac") {
            NSWorkspace.shared.open([address],withApplicationAt:browser,configuration:NSWorkspace.OpenConfiguration())
        } else { NSWorkspace.shared.open(address) }
    }
    @objc func quit() {
        let alert = NSAlert()
        alert.messageText = "Stop the private ride server?"
        alert.informativeText = "Save your ride first. Your other screens will lose the connection until you open Sihl Ride again."
        alert.addButton(withTitle: "Keep running")
        alert.addButton(withTitle: "Stop server")
        NSApp.activate(ignoringOtherApps:true)
        if alert.runModal() == .alertSecondButtonReturn { NSApp.terminate(nil) }
    }
}
