import UIKit

@main
final class RideApp: UIResponder, UIApplicationDelegate {}

final class RideScene: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?
    private let ride = RideController()

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession,
               options connectionOptions: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: scene)
        window.rootViewController = ride
        window.tintColor = .rideAccent
        window.makeKeyAndVisible()
        self.window = window
    }

    func sceneDidBecomeActive(_ scene: UIScene) { ride.activate() }
    func sceneWillResignActive(_ scene: UIScene) { ride.deactivate() }
    func sceneDidEnterBackground(_ scene: UIScene) { ride.suspend() }
    func sceneDidDisconnect(_ scene: UIScene) { ride.stop() }
}

extension UIColor {
    static let rideAccent = UIColor(red: 0.79, green: 0.19, blue: 0.08, alpha: 1)
    static let rideBackdrop = UIColor(named: "Backdrop") ?? .white
}

/// Shows a licence or source list that ships inside the app.
final class TextReader: UIViewController {
    private let text: String

    init(title: String, text: String) {
        self.text = text
        super.init(nibName: nil, bundle: nil)
        self.title = title
    }

    required init?(coder: NSCoder) { fatalError("No storyboard") }

    override func loadView() {
        let view = UITextView()
        view.isEditable = false
        view.text = text
        view.font = .preferredFont(forTextStyle: .footnote)
        view.adjustsFontForContentSizeCategory = true
        view.textContainerInset = UIEdgeInsets(top: 16, left: 16, bottom: 16, right: 16)
        view.dataDetectorTypes = .link
        self.view = view
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        navigationItem.rightBarButtonItem = UIBarButtonItem(systemItem: .done, primaryAction: UIAction { [weak self] _ in
            self?.dismiss(animated: true)
        })
    }
}

@MainActor
final class AddressView: UIScrollView, UITextFieldDelegate {
    var onOpen: ((TrustedSite) -> Void)?
    var onLocal: (() -> Void)?
    private let field = UITextField()
    private let feedback = UILabel()

    init(saved: String?, error: String?) {
        super.init(frame: .zero)
        keyboardDismissMode = .interactive
        contentInsetAdjustmentBehavior = .never
        let stack = UIStackView()
        stack.axis = .vertical
        stack.spacing = 14
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        let wide = stack.widthAnchor.constraint(equalTo: frameLayoutGuide.widthAnchor, constant: -48)
        wide.priority = .defaultHigh
        let fit = contentLayoutGuide.heightAnchor.constraint(equalTo: frameLayoutGuide.heightAnchor)
        fit.priority = .defaultLow
        NSLayoutConstraint.activate([
            contentLayoutGuide.widthAnchor.constraint(equalTo: frameLayoutGuide.widthAnchor),
            contentLayoutGuide.heightAnchor.constraint(greaterThanOrEqualTo: frameLayoutGuide.heightAnchor),
            stack.centerXAnchor.constraint(equalTo: contentLayoutGuide.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: contentLayoutGuide.centerYAnchor),
            stack.topAnchor.constraint(greaterThanOrEqualTo: contentLayoutGuide.topAnchor, constant: 24),
            stack.bottomAnchor.constraint(lessThanOrEqualTo: contentLayoutGuide.bottomAnchor, constant: -24),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 460), wide, fit
        ])

        func label(_ text: String, _ style: UIFont.TextStyle, _ color: UIColor) {
            let label = UILabel()
            label.font = .preferredFont(forTextStyle: style)
            label.adjustsFontForContentSizeCategory = true
            label.textColor = color
            label.text = text
            label.numberOfLines = 0
            stack.addArrangedSubview(label)
        }
        let symbol = UIImageView(image: UIImage(named: "Mark"))
        symbol.contentMode = .left
        symbol.heightAnchor.constraint(equalToConstant: 64).isActive = true
        stack.addArrangedSubview(symbol)
        label("Viro", .largeTitle, .label)
        (stack.arrangedSubviews.last as? UILabel)?.font = UIFontMetrics(forTextStyle: .largeTitle)
            .scaledFont(for: .systemFont(ofSize: 38, weight: .heavy))
        label("Enter the HTTPS address of your own Viro server. Only trust a server you control. It can read the sensors you pair and change trainer resistance.", .body, .secondaryLabel)

        field.placeholder = "https://…/"
        field.accessibilityLabel = "Ride address"
        field.text = saved
        field.borderStyle = .roundedRect
        field.font = .preferredFont(forTextStyle: .body)
        field.adjustsFontForContentSizeCategory = true
        field.autocapitalizationType = .none
        field.autocorrectionType = .no
        field.smartDashesType = .no
        field.smartQuotesType = .no
        field.spellCheckingType = .no
        field.keyboardType = .URL
        field.returnKeyType = .go
        field.clearButtonMode = .whileEditing
        field.delegate = self
        field.heightAnchor.constraint(greaterThanOrEqualToConstant: 50).isActive = true
        stack.addArrangedSubview(field)

        feedback.text = error
        feedback.textColor = .systemOrange
        feedback.numberOfLines = 0
        feedback.font = .preferredFont(forTextStyle: .callout)
        feedback.adjustsFontForContentSizeCategory = true
        feedback.isHidden = error == nil
        stack.addArrangedSubview(feedback)

        var config = UIButton.Configuration.filled()
        config.title = "Trust and open ride"
        config.baseForegroundColor = .rideBackdrop
        config.baseBackgroundColor = .rideAccent
        config.buttonSize = .large
        config.cornerStyle = .large
        let open = UIButton(configuration: config, primaryAction: UIAction { [weak self] _ in self?.submit() })
        open.heightAnchor.constraint(greaterThanOrEqualToConstant: 50).isActive = true
        stack.addArrangedSubview(open)

        var plain = UIButton.Configuration.plain()
        plain.title = "Ride on this device instead"
        plain.baseForegroundColor = .rideAccent
        plain.buttonSize = .large
        let here = UIButton(configuration: plain, primaryAction: UIAction { [weak self] _ in self?.onLocal?() })
        here.heightAnchor.constraint(greaterThanOrEqualToConstant: 44).isActive = true
        stack.addArrangedSubview(here)

        label("You don’t need a server to ride. This device remembers the address. Double-tap the ride with two fingers to change it, or use the app’s settings.", .footnote, .secondaryLabel)
    }

    required init?(coder: NSCoder) { fatalError("No storyboard") }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool { submit(); return true }

    override func layoutSubviews() {
        super.layoutSubviews()
        if field.isFirstResponder { scrollRectToVisible(field.convert(field.bounds, to: self).insetBy(dx: 0, dy: -14), animated: false) }
    }

    private func submit() {
        guard let site = TrustedSite(field.text ?? "") else {
            feedback.text = "Use an HTTPS address with a host and optional path. Remove login details, query strings and fragments."
            feedback.isHidden = false
            field.resignFirstResponder()
            UIAccessibility.post(notification: .announcement, argument: feedback.text)
            return
        }
        field.resignFirstResponder()
        onOpen?(site)
    }
}
