import UIKit
import CoreBluetooth

/// Only a tap on Pair grants access. The web page never receives the scan results.
@MainActor
final class DevicePicker: UITableViewController {
    struct Choice {
        let peripheral: CBPeripheral
        let name: String
        let detail: String
        let side: RideSide?
    }

    var onScan: (() -> Void)?
    var onClose: ((Choice?) -> Void)?
    private var choices = [Choice]()
    private(set) var scanning = false
    private var selected: IndexPath?
    private let site: String
    private let scope: String
    private var status = "Wake your device and keep it nearby."

    init(site: TrustedSite, request: DeviceRequest) {
        self.site = site.label
        scope = request.permissionText + (site.isBuiltIn
            ? " Viro remembers the device for your next rides." : " Access lasts for this page only.")
        super.init(style: .insetGrouped)
        title = "Choose a device"
        navigationItem.leftBarButtonItem = UIBarButtonItem(
            barButtonSystemItem: .cancel, target: self, action: #selector(cancel))
        navigationItem.rightBarButtonItem = UIBarButtonItem(
            title: "Pair", style: .done, target: self, action: #selector(pair))
        navigationItem.rightBarButtonItem?.isEnabled = false
    }

    required init?(coder: NSCoder) { fatalError("No storyboard") }

    func update(_ message: String) {
        status = message
        tableView.reloadData()
    }

    func add(_ choice: Choice) {
        if let known = choices.firstIndex(where: { $0.peripheral.identifier == choice.peripheral.identifier }) {
            // The side can arrive in a later message than the name.
            guard choices[known].side == nil, choice.side != nil else { return }
            choices[known] = choice
        } else {
            guard choices.count < 60 else { return }
            choices.append(choice)
        }
        tableView.reloadData()
    }

    @objc private func cancel() { onClose?(nil) }

    @objc private func pair() {
        guard let selected, choices.indices.contains(selected.row) else { return }
        onClose?(choices[selected.row])
    }

    override func numberOfSections(in tableView: UITableView) -> Int { 2 }

    override func tableView(_ tableView: UITableView, titleForHeaderInSection section: Int) -> String? {
        section == 1 && scanning ? "Matching devices" : nil
    }

    override func tableView(_ tableView: UITableView, titleForFooterInSection section: Int) -> String? {
        section == 0 ? nil : status
    }

    override func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        section == 0 ? 1 : (scanning ? choices.count : 1)
    }

    override func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        let cell = UITableViewCell(style: .subtitle, reuseIdentifier: nil)
        var content = cell.defaultContentConfiguration()
        if indexPath.section == 0 {
            content.text = site
            content.textProperties.numberOfLines = 0
            content.secondaryText = scope
            content.secondaryTextProperties.numberOfLines = 0
            content.image = UIImage(systemName: "lock.shield")
            cell.selectionStyle = .none
        } else if scanning {
            let choice = choices[indexPath.row]
            content.text = choice.side?.title(choice.name) ?? choice.name
            content.textProperties.numberOfLines = 0
            content.secondaryText = [choice.side?.advice, choice.detail].compactMap { $0 }.joined(separator: " · ")
            content.secondaryTextProperties.numberOfLines = 0
            content.image = UIImage(systemName: "sensor.tag.radiowaves.forward")
            cell.accessoryType = indexPath == selected ? .checkmark : .none
        } else {
            content.text = "Scan for devices"
            content.textProperties.color = view.tintColor
            content.image = UIImage(systemName: "antenna.radiowaves.left.and.right")
        }
        cell.contentConfiguration = content
        return cell
    }

    override func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
        guard indexPath.section == 1 else { return }
        if !scanning {
            scanning = true
            update("Looking for nearby devices…")
            onScan?()
            return
        }
        selected = indexPath
        navigationItem.rightBarButtonItem?.isEnabled = true
        tableView.reloadData()
    }
}
