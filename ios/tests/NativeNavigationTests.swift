import Foundation

@main
struct NativeNavigationTests {
    static func main() throws {
        let origin = URL(string: "https://maia.example:8443")!
        let contract = URL(fileURLWithPath: CommandLine.arguments[1])
        let navigation = NativeNavigation(origin: origin, entries: try WebsiteEntries.read(from: contract))
        let page = navigation.entryURL
        let legacy = URL(string: "/iphone", relativeTo: origin)!.absoluteURL
        let document = URL(string: "/api/contract", relativeTo: origin)!.absoluteURL
        let external = URL(string: "https://another.example")!
        let calendar = URL(string: "https://accounts.google.com/o/oauth2/v2/auth")!

        precondition(navigation.action(to: page, from: page, embedded: false, newWindow: false, download: false, link: true) == .allow)
        precondition(navigation.action(to: document, from: page, embedded: false, newWindow: true, download: false, link: true) == .loadInView)
        precondition(navigation.action(to: document, from: page, embedded: false, newWindow: false, download: true, link: true) == .download)
        precondition(navigation.action(to: external, from: page, embedded: true, newWindow: false, download: false, link: false) == .allow)
        precondition(navigation.action(to: external, from: page, embedded: false, newWindow: false, download: false, link: true) == .openExternally)
        precondition(navigation.action(to: external, from: page, embedded: false, newWindow: false, download: false, link: false) == .cancel)
        precondition(navigation.action(to: calendar, from: page, embedded: false, newWindow: false, download: false, link: false) == .legacyCalendar)
        precondition(navigation.action(to: calendar, from: external, embedded: false, newWindow: false, download: false, link: false) == .cancel)

        precondition(navigation.response(to: document, mainFrame: true, disposition: "attachment; filename=contract.pdf", canDisplay: true) == .download)
        precondition(navigation.response(to: external, mainFrame: true, disposition: "attachment", canDisplay: true) == .cancel)
        precondition(navigation.response(to: external, mainFrame: false, disposition: nil, canDisplay: true) == .allow)

        let crm = "/crm?section=advisors"
        precondition(navigation.browserDestination(crm, source: page, mainFrame: true)?.absoluteString == "https://maia.example:8443/crm?section=advisors")
        precondition(navigation.browserDestination(crm, source: external, mainFrame: true) == nil)
        precondition(navigation.browserDestination(crm, source: page, mainFrame: false) == nil)
        precondition(navigation.browserDestination("//another.example/crm", source: page, mainFrame: true) == nil)

        precondition(page.path == "/iOS")
        precondition(navigation.isEntry(legacy))
        precondition(navigation.legacyEntry(for: page, status: 404, mainFrame: true) == legacy)
        precondition(navigation.legacyEntry(for: page, status: 503, mainFrame: true) == nil)
        precondition(navigation.legacyEntry(for: legacy, status: 404, mainFrame: true) == nil)
        precondition(navigation.legacyEntry(for: page, status: 404, mainFrame: false) == nil)

        print("21 comprobaciones de navegación nativa aprobadas")
    }
}
