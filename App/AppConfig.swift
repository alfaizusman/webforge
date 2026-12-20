import SwiftUI
import UIKit

/// Build-time configuration baked into the app by scripts/prepare.py.
/// One site = one app: changing any of this means rebuilding the IPA.
struct AppConfig: Decodable {
    var url: String
    var appName: String
    var themeColor: String
    var backgroundAudio: Bool
    var pictureInPicture: Bool
    var popupBlocker: Bool
    var downloads: Bool
    var floatingControls: Bool
    var keepAwake: Bool
    var privateMode: Bool
    var appLock: Bool
    var desktopMode: Bool
    var hideStatusBar: Bool
    var respectSafeArea: Bool
    var orientation: String        // auto | portrait | landscape
    var externalLinks: String      // safari | in_app | block

    static let fallback = AppConfig(
        url: "https://example.com",
        appName: "WebForge",
        themeColor: "#111827",
        backgroundAudio: true,
        pictureInPicture: true,
        popupBlocker: true,
        downloads: true,
        floatingControls: true,
        keepAwake: false,
        privateMode: false,
        appLock: false,
        desktopMode: false,
        hideStatusBar: false,
        respectSafeArea: true,
        orientation: "auto",
        externalLinks: "safari"
    )

    static func load() -> AppConfig {
        guard let fileURL = Bundle.main.url(forResource: "Config", withExtension: "json"),
              let data = try? Data(contentsOf: fileURL),
              let config = try? JSONDecoder().decode(AppConfig.self, from: data)
        else {
            return .fallback
        }
        return config
    }

    var homeURL: URL {
        URL(string: url) ?? URL(string: "https://example.com")!
    }

    var homeHost: String {
        homeURL.host?.lowercased() ?? ""
    }

    var themeUIColor: UIColor {
        UIColor(hex: themeColor) ?? UIColor(red: 0.07, green: 0.09, blue: 0.15, alpha: 1)
    }

    var themeSwiftUIColor: Color {
        Color(themeUIColor)
    }

    /// White or black text, whichever reads better on the theme color.
    var onThemeColor: Color {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        themeUIColor.getRed(&r, green: &g, blue: &b, alpha: &a)
        let luminance = 0.299 * r + 0.587 * g + 0.114 * b
        return luminance > 0.6 ? .black : .white
    }
}

extension UIColor {
    convenience init?(hex: String) {
        var value = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        if value.hasPrefix("#") { value.removeFirst() }
        if value.count == 3 {
            value = value.map { "\($0)\($0)" }.joined()
        }
        guard value.count == 6, let number = UInt32(value, radix: 16) else {
            return nil
        }
        self.init(
            red: CGFloat((number >> 16) & 0xFF) / 255,
            green: CGFloat((number >> 8) & 0xFF) / 255,
            blue: CGFloat(number & 0xFF) / 255,
            alpha: 1
        )
    }
}
