import UIKit
import WebKit

final class MaiaViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private static let siteOrigin: URL = {
#if DEBUG
        let developmentOriginKey = "MAIA_DEVELOPMENT_ORIGIN"
        let preferences = UserDefaults.standard
        let value = ProcessInfo.processInfo.environment[developmentOriginKey]
            ?? preferences.string(forKey: developmentOriginKey)
            ?? Bundle.main.object(forInfoDictionaryKey: "MaiaDevelopmentOrigin") as? String
        if let value,
           let origin = URL(string: value), origin.scheme == "https", origin.host != nil {
            preferences.set(value, forKey: developmentOriginKey)
            return origin
        }
#endif
        return URL(string: "https://sandbox.elmenlabs.com/")!
    }()

    private static let entryURL = siteOrigin.appendingPathComponent("iphone")

    private let buttonSize: CGFloat = 44
    private let buttonSpacing: CGFloat = 8
    private let webView: WKWebView = {
        let configuration = WKWebViewConfiguration()
#if DEBUG
        if ProcessInfo.processInfo.environment["MAIA_EPHEMERAL_WEB_SESSION"] == "1" {
            configuration.websiteDataStore = .nonPersistent()
        }
#endif
        return WKWebView(frame: .zero, configuration: configuration)
    }()
    private let errorNotice = UILabel()
    private let loading = UIActivityIndicatorView(style: .medium)
    private var failedURL: URL?
    private var resetsHomeScroll = false
    private var downloads: [WKDownload: URL] = [:]

    private lazy var backButton = floatingButton(
        symbol: "chevron.backward", label: "Atrás", action: #selector(goBack)
    )
    private lazy var reloadButton = floatingButton(
        symbol: "arrow.clockwise", label: "Recargar", action: #selector(reload)
    )
    private var historyObservation: NSKeyValueObservation?

    override func viewDidLoad() {
        super.viewDidLoad()
        let background = UIColor(named: "MaiaBackground") ?? .white
        view.backgroundColor = background

        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        webView.isOpaque = false
        webView.backgroundColor = .clear
        webView.underPageBackgroundColor = .clear
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.scrollView.keyboardDismissMode = .interactive

        historyObservation = webView.observe(\.canGoBack, options: [.initial, .new]) {
            [weak self] webView, _ in self?.backButton.isEnabled = webView.canGoBack
        }

        errorNotice.text = "No se pudo cargar Maia. Toca Recargar para volver a intentar."
        errorNotice.textAlignment = .center
        errorNotice.backgroundColor = background
        errorNotice.numberOfLines = 0
        errorNotice.font = .preferredFont(forTextStyle: .body)
        errorNotice.adjustsFontForContentSizeCategory = true
        errorNotice.isHidden = true

        for subview in [webView, errorNotice, loading, backButton, reloadButton] {
            subview.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(subview)
        }
        let safeArea = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            webView.topAnchor.constraint(equalTo: view.topAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            webView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            backButton.leadingAnchor.constraint(equalTo: safeArea.leadingAnchor, constant: 16),
            reloadButton.trailingAnchor.constraint(equalTo: safeArea.trailingAnchor, constant: -16),
            errorNotice.leadingAnchor.constraint(equalTo: safeArea.leadingAnchor, constant: 24),
            errorNotice.trailingAnchor.constraint(equalTo: safeArea.trailingAnchor, constant: -24),
            errorNotice.centerYAnchor.constraint(equalTo: webView.centerYAnchor),
            loading.centerXAnchor.constraint(equalTo: webView.centerXAnchor),
            loading.centerYAnchor.constraint(equalTo: webView.centerYAnchor),
        ])
        for button in [backButton, reloadButton] {
            NSLayoutConstraint.activate([
                button.bottomAnchor.constraint(equalTo: safeArea.bottomAnchor, constant: -buttonSpacing),
                button.widthAnchor.constraint(equalToConstant: buttonSize),
                button.heightAnchor.constraint(equalToConstant: buttonSize),
            ])
        }
        reload()
    }

    override func viewSafeAreaInsetsDidChange() {
        super.viewSafeAreaInsetsDidChange()
        publishSafeAreaInsets()
    }

    func restoreFullBleedLayout() {
        guard isViewLoaded else { return }
        // The iPhone page already reserves room for the system and the floating buttons.
        if #available(iOS 26.0, *), webView.obscuredContentInsets != .zero {
            webView.obscuredContentInsets = .zero
        }
        view.layoutIfNeeded()
        publishSafeAreaInsets()
    }

    private func publishSafeAreaInsets() {
        guard let url = webView.url, isSandbox(url) else { return }
        let insets = view.safeAreaInsets
        webView.evaluateJavaScript("""
            window.maiaIPhoneInsets = {
                top: \(insets.top),
                right: \(insets.right),
                bottom: \(insets.bottom),
                left: \(insets.left),
                controls: \(buttonSize + 2 * buttonSpacing)
            };
            window.dispatchEvent(new Event('maia:iphone-insets'));
            """, completionHandler: nil)
    }

    private func floatingButton(symbol: String, label: String, action: Selector) -> UIButton {
        var configuration: UIButton.Configuration
        if #available(iOS 26.0, *) {
            configuration = .clearGlass()
        } else {
            configuration = .tinted()
            configuration.baseBackgroundColor = .systemBackground
        }
        configuration.cornerStyle = .capsule
        configuration.image = UIImage(systemName: symbol)
        configuration.preferredSymbolConfigurationForImage = UIImage.SymbolConfiguration(
            pointSize: 18, weight: .semibold
        )
        configuration.baseForegroundColor = UIColor(red: 24 / 255, green: 59 / 255, blue: 50 / 255, alpha: 1)
        let button = UIButton(configuration: configuration)
        button.accessibilityLabel = label
        button.addTarget(self, action: action, for: .touchUpInside)
        return button
    }

    @objc private func goBack() {
        webView.goBack()
    }

    @objc private func reload() {
        let destination = failedURL ?? webView.url ?? Self.entryURL
        resetsHomeScroll = destination == Self.entryURL
        if let failedURL {
            webView.load(URLRequest(url: failedURL))
        } else if webView.url == Self.entryURL {
            // WebKit otherwise restores the document offset it used to reveal the keyboard field.
            webView.evaluateJavaScript("""
                history.scrollRestoration = 'manual';
                window.scrollTo({ top: 0, left: 0, behavior: 'instant' });
                """) { [weak self] _, _ in
                    guard let self, self.webView.url == destination else { return }
                    self.webView.reload()
                }
        } else if webView.url != nil {
            webView.reload()
        } else {
            webView.load(URLRequest(url: Self.entryURL))
        }
    }

    private func isSandbox(_ url: URL) -> Bool {
        url.scheme == "https" && url.host == Self.siteOrigin.host && (url.port ?? 443) == (Self.siteOrigin.port ?? 443)
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = action.request.url else {
            decisionHandler(.cancel)
            return
        }

        // Embedded maps and media may have their own HTTPS origin.
        if action.targetFrame?.isMainFrame == false {
            decisionHandler(["https", "about", "blob", "data"].contains(url.scheme ?? "") ? .allow : .cancel)
            return
        }

        if isSandbox(url) {
            if action.shouldPerformDownload {
                decisionHandler(.download)
            } else if action.targetFrame == nil {
                decisionHandler(.cancel)
                webView.load(action.request)
            } else {
                decisionHandler(.allow)
            }
            return
        }

        decisionHandler(.cancel)
        if url.scheme == "https", url.host == "accounts.google.com", url.path == "/o/oauth2/v2/auth",
           let source = action.sourceFrame.request.url, isSandbox(source) {
            openCalendarInBrowser()
        } else if action.navigationType == .linkActivated,
                  ["https", "http", "tel", "mailto", "whatsapp"].contains(url.scheme ?? "") {
            UIApplication.shared.open(url)
        }
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
    ) {
        guard response.isForMainFrame else {
            decisionHandler(.allow)
            return
        }
        guard let url = response.response.url, isSandbox(url) else {
            decisionHandler(.cancel)
            return
        }
        let http = response.response as? HTTPURLResponse
        let disposition = http?.value(forHTTPHeaderField: "Content-Disposition")
        let isAttachment = disposition?.split(separator: ";").first?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "attachment"
        decisionHandler(isAttachment || !response.canShowMIMEType ? .download : .allow)
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        errorNotice.isHidden = true
        failedURL = nil
        if webView.backForwardList.currentItem == nil {
            loading.startAnimating()
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        restoreFullBleedLayout()
        if resetsHomeScroll && webView.url == Self.entryURL {
            webView.scrollView.setContentOffset(.zero, animated: false)
        }
        resetsHomeScroll = false
        loading.stopAnimating()
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        showLoadError(error)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        showLoadError(error)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        reload()
    }

    private func showLoadError(_ error: Error) {
        loading.stopAnimating()
        let error = error as NSError
        // WebKit also reports a policy cancellation when a navigation becomes a download.
        guard !(error.domain == NSURLErrorDomain && error.code == NSURLErrorCancelled),
              !(error.domain == "WebKitErrorDomain" && error.code == 102)
        else { return }
        let url = error.userInfo[NSURLErrorFailingURLErrorKey] as? URL
        failedURL = url.flatMap { isSandbox($0) ? $0 : nil } ?? webView.url ?? Self.entryURL
        errorNotice.isHidden = false
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptConfirmPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping (Bool) -> Void
    ) {
        guard let origin = frame.request.url, isSandbox(origin), presentedViewController == nil else {
            completionHandler(false)
            return
        }
        let alert = UIAlertController(title: "Maia", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "Cancelar", style: .cancel) { _ in completionHandler(false) })
        alert.addAction(UIAlertAction(title: "Aceptar", style: .default) { _ in completionHandler(true) })
        present(alert, animated: true)
    }

    private func openCalendarInBrowser() {
        guard presentedViewController == nil else { return }

        let alert = UIAlertController(
            title: "Conectar Google Calendar",
            message: "Abre el CRM en tu navegador e inicia sesión ahí para conectar la cuenta de Google.",
            preferredStyle: .alert
        )
        alert.addAction(UIAlertAction(title: "Cancelar", style: .cancel))
        alert.addAction(UIAlertAction(title: "Abrir CRM", style: .default) { _ in
            UIApplication.shared.open(Self.siteOrigin.appendingPathComponent("crm"))
        })
        present(alert, animated: true)
    }
}

extension MaiaViewController: WKDownloadDelegate {
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        loading.stopAnimating()
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        loading.stopAnimating()
        download.delegate = self
    }

    func download(
        _ download: WKDownload,
        decideDestinationUsing response: URLResponse,
        suggestedFilename: String,
        completionHandler: @escaping (URL?) -> Void
    ) {
        guard let url = response.url, isSandbox(url) else {
            completionHandler(nil)
            return
        }
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        } catch {
            completionHandler(nil)
            showDownloadError()
            return
        }
        let name = (suggestedFilename as NSString).lastPathComponent
        let file = directory.appendingPathComponent(["", ".", "..", "/"].contains(name) ? "Documento" : name)
        downloads[download] = file
        completionHandler(file)
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard let file = downloads.removeValue(forKey: download) else { return }

        let share = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        share.popoverPresentationController?.sourceView = reloadButton
        share.completionWithItemsHandler = { _, _, _, _ in
            try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
        }
        (presentedViewController ?? self).present(share, animated: true)
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if let file = downloads.removeValue(forKey: download) {
            try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
        }
        showDownloadError()
    }

    private func showDownloadError() {
        guard presentedViewController == nil else { return }

        let alert = UIAlertController(title: "No se pudo descargar el archivo", message: nil, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "Aceptar", style: .default))
        present(alert, animated: true)
    }
}
