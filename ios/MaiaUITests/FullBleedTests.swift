import UIKit
import XCTest

@MainActor
final class FullBleedTests: XCTestCase {
    private let app = XCUIApplication()

    override func setUp() {
        super.setUp()
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app.launchEnvironment["MAIA_EPHEMERAL_WEB_SESSION"] = "1"
        app.launchEnvironment["MAIA_FULL_BLEED_PROBE"] = "1"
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
        assertFullBleedHome(named: "after-keyboard")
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
        let screenshot = capture(name)
        assertWebPixels(screenshot, windowHeight: window.frame.height, file: file, line: line)
        XCTAssertTrue(menu.isHittable, file: file, line: line)
        XCTAssertTrue(reload.isHittable, file: file, line: line)
        XCTAssertEqual(web.frame.minY, window.frame.minY, accuracy: 1, file: file, line: line)
        XCTAssertEqual(web.frame.maxY, window.frame.maxY, accuracy: 1, file: file, line: line)
        XCTAssertGreaterThan(menu.frame.minY, web.frame.minY, file: file, line: line)
        XCTAssertLessThan(menu.frame.minY, web.frame.minY + 100, file: file, line: line)
        XCTAssertLessThan(inventory.frame.maxY, reload.frame.minY, file: file, line: line)

    }

    private func assertWebPixels(
        _ screenshot: XCUIScreenshot, windowHeight: CGFloat, file: StaticString, line: UInt
    ) {
        guard let image = screenshot.image.cgImage, windowHeight > 0 else {
            XCTFail("No se pudo leer la captura de la app.", file: file, line: line)
            return
        }
        let scale = CGFloat(image.height) / windowHeight
        for (edge, expectedLowChannel) in [("superior", 1), ("inferior", 0)] {
            for horizontalFraction in [0.24, 0.76] {
                // Sample away from rounded corners, status text and the home indicator.
                let x = Int(Double(image.width) * horizontalFraction)
                let found = [12, 18, 24].contains { points in
                    let inset = Int(CGFloat(points) * scale)
                    let y = edge == "superior" ? inset : image.height - 1 - inset
                    guard let pixel = image.cropping(to: CGRect(x: x, y: y, width: 1, height: 1)),
                          let context = CGContext(
                              data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                              space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue
                          ), let data = context.data else { return false }
                    context.draw(pixel, in: CGRect(x: 0, y: 0, width: 1, height: 1))
                    let rgb = data.assumingMemoryBound(to: UInt8.self)
                    return rgb[expectedLowChannel] < 100 && rgb[1 - expectedLowChannel] > 170 && rgb[2] > 170
                }
                XCTAssertTrue(found, "El contenido web no llega al borde \(edge) en x=\(x).", file: file, line: line)
            }
        }
    }

    private var inventoryLink: XCUIElement {
        app.webViews.firstMatch.links.matching(NSPredicate(format: "label BEGINSWITH %@", "Explora todas las propiedades")).firstMatch
    }

    @discardableResult
    private func capture(_ name: String) -> XCUIScreenshot {
        let screenshot = app.screenshot()
        let attachment = XCTAttachment(screenshot: screenshot)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        return screenshot
    }
}
