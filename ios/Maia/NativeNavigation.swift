import Foundation

struct WebsiteEntries: Decodable {
    let ios: String
    let legacyIOS: String

    private struct Contract: Decodable {
        let entries: WebsiteEntries
    }

    static func read(from url: URL) throws -> WebsiteEntries {
        try JSONDecoder().decode(Contract.self, from: Data(contentsOf: url)).entries
    }
}

struct NativeNavigation {
    enum Action: Equatable {
        case allow, cancel, loadInView, download, openExternally, legacyCalendar
    }

    let origin: URL
    let entries: WebsiteEntries

    var entryURL: URL { origin.appendingPathComponent(entries.ios) }
    private var legacyEntryURL: URL { origin.appendingPathComponent(entries.legacyIOS) }

    func isEntry(_ url: URL?) -> Bool {
        url == entryURL || url == legacyEntryURL
    }

    func legacyEntry(for url: URL?, status: Int?, mainFrame: Bool) -> URL? {
        guard mainFrame, status == 404, url == entryURL else { return nil }
        return legacyEntryURL
    }

    func isSite(_ url: URL) -> Bool {
        url.scheme == "https" && url.host == origin.host && (url.port ?? 443) == (origin.port ?? 443)
    }

    func action(
        to url: URL, from source: URL?,
        embedded: Bool, newWindow: Bool, download: Bool, link: Bool
    ) -> Action {
        if embedded {
            return ["https", "about", "blob", "data"].contains(url.scheme ?? "") ? .allow : .cancel
        }
        if isSite(url) {
            if download { return .download }
            return newWindow ? .loadInView : .allow
        }
        // A new app can still load a deployment that predates the explicit browser handoff.
        if let source, isSite(source), url.scheme == "https",
           url.host == "accounts.google.com", url.path == "/o/oauth2/v2/auth" {
            return .legacyCalendar
        }
        return link && ["https", "http", "tel", "mailto", "whatsapp"].contains(url.scheme ?? "")
            ? .openExternally : .cancel
    }

    func response(to url: URL?, mainFrame: Bool, disposition: String?, canDisplay: Bool) -> Action {
        guard mainFrame else { return .allow }
        guard let url, isSite(url) else { return .cancel }
        let attachment = disposition?.split(separator: ";").first?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "attachment"
        return attachment || !canDisplay ? .download : .allow
    }

    func browserDestination(_ path: String, source: URL?, mainFrame: Bool) -> URL? {
        guard mainFrame, let source, isSite(source), path.hasPrefix("/"), !path.hasPrefix("//"),
              let url = URL(string: path, relativeTo: origin)?.absoluteURL, isSite(url) else { return nil }
        return url
    }
}
