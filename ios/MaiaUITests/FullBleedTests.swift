import XCTest

@MainActor
final class FullBleedTests: XCTestCase {
    private let app = XCUIApplication()

    override func setUp() {
        super.setUp()
        continueAfterFailure = false
        app.launchEnvironment["MAIA_EPHEMERAL_WEB_SESSION"] = "1"
        app.launch()
    }

    func testTheWebViewFillsTheScreenAfterReturningAndRelaunching() {
        assertFullBleedHome(named: "initial")

        XCUIDevice.shared.press(.home)
        app.activate()
        assertFullBleedHome(named: "after-background")

        inventoryLink.tap()
        XCTAssertTrue(app.webViews.firstMatch.staticTexts["Explora el inventario"].waitForExistence(timeout: 10))
        app.terminate()
        app.launch()
        assertFullBleedHome(named: "after-relaunch")
    }

    func testTheComposerKeepsItsLayoutAfterTheKeyboardClosesAndThePageReloads() {
        assertFullBleedHome(named: "before-keyboard")
        let composer = app.webViews.firstMatch.textViews["Describe la propiedad que buscas"]
        XCTAssertTrue(composer.waitForExistence(timeout: 10))
        composer.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
        composer.typeText("Rentar")

        XCUIDevice.shared.press(.home)
        app.activate()
        XCTAssertEqual(composer.value as? String, "Rentar")
        if app.keyboards.firstMatch.exists {
            let done = app.toolbars.buttons.matching(NSPredicate(format: "label IN %@", ["Done", "Listo", "Aceptar", "OK"])).firstMatch
            if done.exists {
                done.tap()
            } else {
                app.webViews.firstMatch.swipeDown()
            }
        }
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 10))
        let reload = app.buttons["Recargar"]
        XCTAssertTrue(reload.isHittable)
        reload.tap()
        assertFullBleedHome(named: "after-keyboard-and-reload")
    }

    func testTheConversationCaretInsertsAtTheTappedPosition() {
        assertFullBleedHome(named: "before-conversation")
        let web = app.webViews.firstMatch
        let composer = web.textViews["Describe la propiedad que buscas"]
        composer.tap()
        composer.typeText("Consulta posterior a la reanudación")
        web.buttons["Enviar mensaje"].tap()
        XCTAssertTrue(web.staticTexts["Retomamos la búsqueda."].waitForExistence(timeout: 25))

        composer.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
        composer.typeText("Rentar")
        composer.coordinate(withNormalizedOffset: CGVector(dx: 0.01, dy: 0.5)).tap()
        composer.typeText("Quiero ")
        XCTAssertEqual(composer.value as? String, "Quiero Rentar")
        composer.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.5)).tap()
        composer.typeText(" en Zapopan")
        XCTAssertEqual(composer.value as? String, "Quiero Rentar en Zapopan")
        capture("caret-in-conversation")
    }

    private func assertFullBleedHome(
        named name: String, file: StaticString = #filePath, line: UInt = #line
    ) {
        let window = app.windows.firstMatch
        let web = app.webViews.firstMatch
        let menu = web.buttons["Menú"]
        let reload = app.buttons["Recargar"]
        let inventory = inventoryLink

        XCTAssertTrue(menu.waitForExistence(timeout: 20), file: file, line: line)
        XCTAssertTrue(inventory.waitForExistence(timeout: 10), file: file, line: line)
        capture(name)
        XCTAssertTrue(menu.isHittable, file: file, line: line)
        XCTAssertTrue(reload.isHittable, file: file, line: line)
        XCTAssertEqual(web.frame.minY, window.frame.minY, accuracy: 1, file: file, line: line)
        XCTAssertEqual(web.frame.maxY, window.frame.maxY, accuracy: 1, file: file, line: line)
        XCTAssertGreaterThan(menu.frame.minY, web.frame.minY, file: file, line: line)
        XCTAssertLessThan(menu.frame.minY, web.frame.minY + 100, file: file, line: line)
        XCTAssertLessThan(inventory.frame.maxY, reload.frame.minY, file: file, line: line)

    }

    private var inventoryLink: XCUIElement {
        app.webViews.firstMatch.links.matching(NSPredicate(format: "label BEGINSWITH %@", "Explora todas las propiedades")).firstMatch
    }

    private func capture(_ name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }
}
