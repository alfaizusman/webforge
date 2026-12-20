import SwiftUI
import UIKit
import WebKit

/// Shared state between the SwiftUI chrome (splash, floating controls,
/// error overlay) and the underlying WKWebView.
final class BrowserModel: ObservableObject {
    @Published var isLoading = true
    @Published var hasLoadedOnce = false
    @Published var canGoBack = false
    @Published var canGoForward = false
    @Published var errorMessage: String?
    @Published var shareFile: ShareFile?

    weak var webView: WKWebView?
    let config: AppConfig

    init(config: AppConfig) {
        self.config = config
    }

    func goBack() { webView?.goBack() }
    func goForward() { webView?.goForward() }
    func reload() {
        errorMessage = nil
        if webView?.url == nil {
            webView?.load(URLRequest(url: config.homeURL))
        } else {
            webView?.reload()
        }
    }

    /// WKWebView has no automatic PiP on swipe-home and many players hide
    /// their own PiP button, so offer an explicit trigger: ask the page's
    /// largest playing <video> to enter picture-in-picture.
    func enterPictureInPicture() {
        let script = """
        (function() {
          var videos = Array.from(document.querySelectorAll('video'));
          if (!videos.length) return 'no-video';
          videos.sort(function(a, b) {
            return (b.videoWidth * b.videoHeight) - (a.videoWidth * a.videoHeight);
          });
          var video = videos.find(function(v) { return !v.paused; }) || videos[0];
          if (video.webkitSetPresentationMode) {
            video.webkitSetPresentationMode('picture-in-picture');
            return 'webkit';
          }
          if (video.requestPictureInPicture) {
            video.requestPictureInPicture();
            return 'standard';
          }
          return 'unsupported';
        })();
        """
        webView?.evaluateJavaScript(script) { _, _ in }
    }

    func openInSafari() {
        let target = webView?.url ?? config.homeURL
        UIApplication.shared.open(target)
    }

    func clearWebsiteData() {
        guard let webView = webView else { return }
        let store = webView.configuration.websiteDataStore
        store.removeData(
            ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(),
            modifiedSince: .distantPast
        ) { [weak self] in
            DispatchQueue.main.async {
                self?.errorMessage = nil
                self?.webView?.load(URLRequest(url: self?.config.homeURL ?? URL(string: "https://example.com")!))
            }
        }
    }

    func syncNavigationState() {
        canGoBack = webView?.canGoBack ?? false
        canGoForward = webView?.canGoForward ?? false
    }
}

struct ShareFile: Identifiable {
    let id = UUID()
    let url: URL
}

struct ActivityView: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}

struct WebView: UIViewRepresentable {
    let config: AppConfig
    @ObservedObject var model: BrowserModel

    func makeCoordinator() -> Coordinator {
        Coordinator(config: config, model: model)
    }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = config.privateMode
            ? .nonPersistent()
            : .default()
        configuration.allowsInlineMediaPlayback = true
        configuration.allowsPictureInPictureMediaPlayback = config.pictureInPicture
        configuration.mediaTypesRequiringUserActionForPlayback = []
        // We handle window.open / target=_blank ourselves in
        // createWebViewWith, applying the popup/external-link policy there.
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = true
        if config.desktopMode {
            configuration.defaultWebpagePreferences.preferredContentMode = .desktop
        }

        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.scrollView.backgroundColor = config.themeUIColor
        webView.backgroundColor = config.themeUIColor
        webView.isOpaque = false
        if config.desktopMode {
            webView.customUserAgent =
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) " +
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15"
        }

        let refresh = UIRefreshControl()
        refresh.addTarget(
            context.coordinator,
            action: #selector(Coordinator.pullToRefresh(_:)),
            for: .valueChanged
        )
        webView.scrollView.refreshControl = refresh
        context.coordinator.refreshControl = refresh

        model.webView = webView
        webView.load(URLRequest(url: config.homeURL))
        return webView
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {
        // Intentionally empty: reloading here would fight SwiftUI updates.
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
        let config: AppConfig
        let model: BrowserModel
        weak var refreshControl: UIRefreshControl?
        private var downloadDestinations: [ObjectIdentifier: URL] = [:]

        /// Sign-in flows bounce through these hosts; they always stay in-app
        /// so logging in doesn't dump the user into Safari mid-flow.
        private static let loginHostSuffixes = [
            "accounts.google.com",
            "appleid.apple.com",
            "login.microsoftonline.com",
            "login.live.com",
            "facebook.com",
            "github.com",
            "auth0.com",
            "okta.com",
            "twitter.com",
            "x.com"
        ]

        private static let externalSchemes: Set<String> = [
            "tel", "mailto", "sms", "facetime", "facetime-audio",
            "itms-apps", "itms-appss", "geo", "maps"
        ]

        init(config: AppConfig, model: BrowserModel) {
            self.config = config
            self.model = model
        }

        @objc func pullToRefresh(_ sender: UIRefreshControl) {
            model.reload()
        }

        // MARK: - Host policy

        private func isSameSite(_ host: String) -> Bool {
            let home = config.homeHost
            guard !home.isEmpty else { return false }
            return host == home
                || host.hasSuffix("." + home)
                || home.hasSuffix("." + host)
        }

        private func isLoginHost(_ host: String) -> Bool {
            Self.loginHostSuffixes.contains {
                host == $0 || host.hasSuffix("." + $0)
            }
        }

        private func staysInApp(_ host: String) -> Bool {
            isSameSite(host) || isLoginHost(host)
        }

        // MARK: - WKNavigationDelegate

        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationAction: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            guard let url = navigationAction.request.url else {
                decisionHandler(.allow)
                return
            }
            let scheme = url.scheme?.lowercased() ?? ""

            if Self.externalSchemes.contains(scheme) {
                UIApplication.shared.open(url)
                decisionHandler(.cancel)
                return
            }
            guard scheme == "http" || scheme == "https" else {
                // about:, blob:, data: and friends load in place; anything
                // else (other apps' URL schemes) goes to the system.
                if ["about", "blob", "data", "javascript"].contains(scheme) {
                    decisionHandler(.allow)
                } else {
                    UIApplication.shared.open(url)
                    decisionHandler(.cancel)
                }
                return
            }

            if config.downloads && navigationAction.shouldPerformDownload {
                decisionHandler(.download)
                return
            }

            // Only user-tapped links to other sites follow the external-link
            // policy. Redirects, form posts and script navigations stay
            // in-app so login/checkout flows don't break.
            let host = url.host?.lowercased() ?? ""
            if navigationAction.navigationType == .linkActivated && !staysInApp(host) {
                switch config.externalLinks {
                case "in_app":
                    decisionHandler(.allow)
                case "block":
                    decisionHandler(.cancel)
                default: // safari
                    UIApplication.shared.open(url)
                    decisionHandler(.cancel)
                }
                return
            }
            decisionHandler(.allow)
        }

        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationResponse: WKNavigationResponse,
            decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
        ) {
            if !navigationResponse.canShowMIMEType {
                decisionHandler(config.downloads ? .download : .cancel)
                return
            }
            decisionHandler(.allow)
        }

        func webView(
            _ webView: WKWebView,
            navigationAction: WKNavigationAction,
            didBecome download: WKDownload
        ) {
            download.delegate = self
        }

        func webView(
            _ webView: WKWebView,
            navigationResponse: WKNavigationResponse,
            didBecome download: WKDownload
        ) {
            download.delegate = self
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            model.isLoading = true
            model.errorMessage = nil
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            model.isLoading = false
            model.hasLoadedOnce = true
            model.syncNavigationState()
            refreshControl?.endRefreshing()
        }

        func webView(
            _ webView: WKWebView,
            didFailProvisionalNavigation navigation: WKNavigation!,
            withError error: Error
        ) {
            handleFailure(error)
        }

        func webView(
            _ webView: WKWebView,
            didFail navigation: WKNavigation!,
            withError error: Error
        ) {
            handleFailure(error)
        }

        private func handleFailure(_ error: Error) {
            model.isLoading = false
            model.syncNavigationState()
            refreshControl?.endRefreshing()
            let nsError = error as NSError
            // -999: a newer navigation replaced this one. 102: WebKit
            // interrupted the load (download/policy). Neither is a real error.
            if nsError.code == NSURLErrorCancelled { return }
            if nsError.domain == "WebKitErrorDomain" && nsError.code == 102 { return }
            model.errorMessage = error.localizedDescription
        }

        // MARK: - WKUIDelegate (popups, JS panels, media capture)

        func webView(
            _ webView: WKWebView,
            createWebViewWith configuration: WKWebViewConfiguration,
            for navigationAction: WKNavigationAction,
            windowFeatures: WKWindowFeatures
        ) -> WKWebView? {
            guard let url = navigationAction.request.url else { return nil }
            let scheme = url.scheme?.lowercased() ?? ""
            guard scheme == "http" || scheme == "https" else {
                UIApplication.shared.open(url)
                return nil
            }

            let host = url.host?.lowercased() ?? ""
            if staysInApp(host) {
                webView.load(navigationAction.request)
                return nil
            }
            // External popup: the popup blocker kills it outright; with the
            // blocker off it follows the external-links policy instead.
            if config.popupBlocker {
                return nil
            }
            switch config.externalLinks {
            case "in_app":
                webView.load(navigationAction.request)
            case "block":
                break
            default:
                UIApplication.shared.open(url)
            }
            return nil
        }

        func webView(
            _ webView: WKWebView,
            runJavaScriptAlertPanelWithMessage message: String,
            initiatedByFrame frame: WKFrameInfo,
            completionHandler: @escaping () -> Void
        ) {
            presentAlert(title: nil, message: message, actions: [
                UIAlertAction(title: "OK", style: .default) { _ in completionHandler() }
            ], onDismissWithoutAction: completionHandler)
        }

        func webView(
            _ webView: WKWebView,
            runJavaScriptConfirmPanelWithMessage message: String,
            initiatedByFrame frame: WKFrameInfo,
            completionHandler: @escaping (Bool) -> Void
        ) {
            presentAlert(title: nil, message: message, actions: [
                UIAlertAction(title: "Cancel", style: .cancel) { _ in completionHandler(false) },
                UIAlertAction(title: "OK", style: .default) { _ in completionHandler(true) }
            ], onDismissWithoutAction: { completionHandler(false) })
        }

        func webView(
            _ webView: WKWebView,
            runJavaScriptTextInputPanelWithPrompt prompt: String,
            defaultText: String?,
            initiatedByFrame frame: WKFrameInfo,
            completionHandler: @escaping (String?) -> Void
        ) {
            let alert = UIAlertController(title: nil, message: prompt, preferredStyle: .alert)
            alert.addTextField { $0.text = defaultText }
            alert.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in
                completionHandler(nil)
            })
            alert.addAction(UIAlertAction(title: "OK", style: .default) { _ in
                completionHandler(alert.textFields?.first?.text)
            })
            present(alert, onDismissWithoutAction: { completionHandler(nil) })
        }

        @available(iOS 15.0, *)
        func webView(
            _ webView: WKWebView,
            requestMediaCapturePermissionFor origin: WKSecurityOrigin,
            initiatedByFrame frame: WKFrameInfo,
            type: WKMediaCaptureType,
            decisionHandler: @escaping (WKPermissionDecision) -> Void
        ) {
            // Granting here lets iOS show its own camera/mic prompt using
            // the usage strings baked into Info.plist.
            decisionHandler(.grant)
        }

        private func presentAlert(
            title: String?,
            message: String,
            actions: [UIAlertAction],
            onDismissWithoutAction: @escaping () -> Void
        ) {
            let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
            actions.forEach { alert.addAction($0) }
            present(alert, onDismissWithoutAction: onDismissWithoutAction)
        }

        private func present(
            _ alert: UIAlertController,
            onDismissWithoutAction: @escaping () -> Void
        ) {
            guard let root = UIApplication.shared.connectedScenes
                .compactMap({ $0 as? UIWindowScene })
                .flatMap({ $0.windows })
                .first(where: { $0.isKeyWindow })?.rootViewController
            else {
                onDismissWithoutAction()
                return
            }
            var top = root
            while let presented = top.presentedViewController {
                top = presented
            }
            top.present(alert, animated: true)
        }

        // MARK: - WKDownloadDelegate

        func download(
            _ download: WKDownload,
            decideDestinationUsing response: URLResponse,
            suggestedFilename: String,
            completionHandler: @escaping (URL?) -> Void
        ) {
            let documents = FileManager.default.urls(
                for: .documentDirectory, in: .userDomainMask
            ).first!
            var destination = documents.appendingPathComponent(suggestedFilename)
            var counter = 1
            while FileManager.default.fileExists(atPath: destination.path) {
                let base = (suggestedFilename as NSString).deletingPathExtension
                let ext = (suggestedFilename as NSString).pathExtension
                let name = ext.isEmpty ? "\(base) (\(counter))" : "\(base) (\(counter)).\(ext)"
                destination = documents.appendingPathComponent(name)
                counter += 1
            }
            downloadDestinations[ObjectIdentifier(download)] = destination
            completionHandler(destination)
        }

        func downloadDidFinish(_ download: WKDownload) {
            if let destination = downloadDestinations.removeValue(
                forKey: ObjectIdentifier(download)
            ) {
                model.shareFile = ShareFile(url: destination)
            }
        }

        func download(
            _ download: WKDownload,
            didFailWithError error: Error,
            resumeData: Data?
        ) {
            model.errorMessage = "Download failed: \(error.localizedDescription)"
        }
    }
}
