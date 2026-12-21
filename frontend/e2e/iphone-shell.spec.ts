import { expect, test } from "@playwright/test";
import { readdirSync } from "node:fs";
import { iosEntry, legacyIOSEntry, propertyPath, siteHref, sitePath } from "../src/shared/lib/site-routes";

test("los destinos montados en Next coinciden con las dos entradas", async ({ request }) => {
  const mounted = readdirSync(`src/app${iosEntry}`, { recursive: true, encoding: "utf8" })
    .filter(path => path.endsWith("page.tsx"))
    .map(path => `/${path.replace(/(?:^|\/)page\.tsx$/, "")}`)
    .sort();
  const declared = [...Object.values(sitePath), propertyPath("[id]")].sort();
  expect(mounted).toEqual(declared);

  const catalog = await request.get("/api/properties?limit=1");
  const { results: [{ id }] } = await catalog.json();
  for (const path of [...Object.values(sitePath), propertyPath(id)]) {
    const web = await request.get(siteHref(path, "browser"), { maxRedirects: 0 });
    const embedded = await request.get(siteHref(path, "iphone"), { maxRedirects: 0 });
    expect(web.status(), path).toBe(200);
    expect(embedded.status(), path).toBe(200);
    expect(await web.text(), path).not.toContain('class="iphone-shell"');
    expect(await embedded.text(), path).toContain('class="iphone-shell"');
  }
  for (const path of ["/api/properties", "//example.invalid", "https://example.invalid", "#inventario", `${iosEntry}/crm`]) {
    expect(siteHref(path, "iphone")).toBe(path);
  }
  expect(siteHref("/?propiedad=1#conversacion", "iphone")).toBe(`${iosEntry}?propiedad=1#conversacion`);
});

test("una app anterior abre su enlace de interés y continúa en la entrada iOS", async ({ page, request }) => {
  const catalog = await request.get("/api/properties?limit=1");
  const { results: [{ id, title }] } = await catalog.json();
  const legacyDetail = `${legacyIOSEntry}${propertyPath(id)}`;
  const response = await page.goto(legacyDetail);
  expect(response?.status()).toBe(200);
  await expect(page).toHaveURL(legacyDetail);
  await expect(page.locator(".iphone-shell")).toBeVisible();
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  const interest = page.getByRole("link", { name: /Me interesa esta propiedad/ });
  await expect(interest).toHaveAttribute("href", `${iosEntry}?propiedad=${id}#conversacion`);

  const sent = page.waitForResponse(result =>
    result.request().method() === "POST" && result.url().endsWith("/messages"));
  await interest.click();
  expect((await sent).ok()).toBe(true);
  await expect(page).toHaveURL(`${iosEntry}#conversacion`);
  await expect(page.locator(".iphone-shell")).toBeVisible();
});

test("la petición de recarga nativa reinicia solo el documento de iPhone", async ({ page }) => {
  for (const path of ["/", iosEntry]) {
    await page.goto(path);
    await page.getByRole("textbox", { name: "Describe la propiedad que buscas" }).fill("Borrador");
    const result = await page.evaluate(() => {
      window.scrollTo({ top: 120, behavior: "instant" });
      window.dispatchEvent(new Event("maia:iphone-home-reload"));
      return { top: window.scrollY, restoration: history.scrollRestoration };
    });
    expect(result).toEqual(path === "/" ? { top: 120, restoration: "auto" } : { top: 0, restoration: "manual" });
  }
});

for (const prefix of ["", iosEntry]) {
  test(`el aviso y el diálogo reintentan la misma consulta en ${prefix || "la web"}`, async ({ page }) => {
    let reads = 0;
    await page.route(/\/api\/properties\?/, (route) => {
      reads++;
      return reads < 3
        ? route.fulfill({ status: 503, json: { detail: "Inventario temporalmente no disponible" } })
        : route.fulfill({ json: { results: [], total: 0, next_offset: null } });
    });
    await page.goto(`${prefix || "/"}#inventario`);
    const inventory = page.locator("#inventario");
    const dialog = page.getByRole("dialog", { name: "No pudimos continuar" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Entendido", exact: true }).click();
    expect(reads).toBe(1);

    await inventory.getByRole("button", { name: "Reintentar", exact: true }).click();
    await expect(dialog).toBeVisible();
    expect(reads).toBe(2);

    await dialog.getByRole("button", { name: "Reintentar", exact: true }).click();
    await expect(inventory.getByText("Aún no hay propiedades con estos filtros.", { exact: true })).toBeVisible();
    await expect(dialog).toBeHidden();
    expect(reads).toBeGreaterThanOrEqual(3);
  });

  test(`la ficha ${prefix ? "de iPhone" : "web"} inicia el chat en su propia entrada`, async ({ page, request }) => {
    const catalog = await request.get("/api/properties?limit=1");
    expect(catalog.ok()).toBe(true);
    const { results: [property] } = await catalog.json();

    await page.goto(`${prefix}/propiedades/${property.id}`);
    await expect(page.getByRole("heading", { name: property.title, exact: true })).toBeVisible();
    const interest = page.getByRole("link", { name: /Me interesa esta propiedad/ });
    const home = prefix || "/";
    await expect(interest).toHaveAttribute("href", `${home}?propiedad=${property.id}#conversacion`);
    const sent = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/messages"));
    await interest.click();
    const response = await sent;
    expect(response.ok()).toBe(true);
    expect(response.request().postDataJSON()).toMatchObject({ property_id: property.id });
    await expect(page).toHaveURL(new RegExp(`${home}#conversacion$`));
    const chat = page.getByRole("region", { name: "Historial y gestiones de la conversación" });
    await expect(chat.getByRole("link", { name: property.title, exact: true })).toHaveAttribute("href", `${prefix}/propiedades/${property.id}`);
  });

  test(`tarjeta y ficha interpretan la misma oferta pública en ${prefix || "la web"}`, async ({ page, request }) => {
    const catalogResponse = await request.get("/api/properties?limit=1");
    const { results: [initial] } = await catalogResponse.json();
    const video = "/api/capture/videos/00000000-0000-4000-8000-000000000214";
    const offer = {
      ...initial, price: "2450", currency: "USD", operation: "rent", is_presale: false, bedrooms: 0,
      details: { ...initial.details, amenities: ["Jardín"], capture_video: video },
    };
    await page.route(/\/api\/properties\?/, route => route.fulfill({ json: {
      results: [offer], total: 1, next_offset: null,
    } }));
    let detailStatus = 200;
    let detail = offer;
    await page.route(`**/api/properties/${offer.id}`, route => route.fulfill({
      status: detailStatus, json: detailStatus === 200 ? detail : { detail: "Ficha no disponible" },
    }));

    await page.goto(`${prefix || "/"}#inventario`);
    const card = page.locator("#inventario .property-card");
    await expect(card.locator(".property-price")).toContainText(/2,450\s*USD \/ mes/);
    await expect(card.locator(".property-specs")).toContainText("0 rec.");
    await expect(card).toHaveCSS("border-radius", "16px");
    await expect(card.locator(".property-photo")).toHaveCSS("aspect-ratio", "16 / 10");
    await card.getByRole("link", { name: "Ver propiedad" }).click();

    const summary = page.getByRole("region", { name: "Resumen del inmueble" });
    await expect(summary.locator(".property-overview-price")).toContainText(/2,450\s*USD\s*\/ mes/);
    await expect(summary.getByText("En renta", { exact: true })).toBeVisible();
    await expect(page.locator(".property-facts div").filter({ hasText: "Recámaras" }).locator("dd")).toHaveText("0");

    await expect(page.getByText("✓ Jardín", { exact: true })).toBeVisible();

    // A cold detail load includes property styles without the capture workflow.
    await page.reload();
    const player = page.locator("video[aria-label='Video de la propiedad']");
    await expect(player).toHaveAttribute("src", video);
    await expect(player).toHaveCSS("max-width", "768px");
    const captureLayoutLoaded = await page.evaluate(() => (
      Array.from(document.styleSheets).some((sheet) => {
        if (sheet.href && new URL(sheet.href).origin !== location.origin) return false;
        return Array.from(sheet.cssRules).some(rule => rule instanceof CSSStyleRule && rule.selectorText === ".capture-page");
      })
    ));
    expect(captureLayoutLoaded).toBe(false);

    detail = { ...offer, price: null, currency: null, is_presale: true, bedrooms: null };
    const refresh = () => page.evaluate(() => window.dispatchEvent(new Event("online")));
    await refresh();
    await expect(summary.getByText("Precio por consultar", { exact: true })).toBeVisible();
    await expect(summary.getByText("En preventa", { exact: true })).toBeVisible();
    await expect(summary.getByText("/ mes", { exact: true })).toHaveCount(0);
    await expect(page.locator(".property-facts div").filter({ hasText: "Recámaras" }).locator("dd")).toHaveText("Por confirmar");

    detailStatus = 503;
    const unavailable = page.waitForResponse(response => response.url().endsWith(`/api/properties/${offer.id}`) && response.status() === 503);
    await refresh();
    await unavailable;
    await expect(page.getByRole("status").filter({ hasText: "Reconectando" })).toBeVisible();
    await expect(summary.getByText("Precio por consultar", { exact: true })).toBeVisible();

    detailStatus = 404;
    await refresh();
    await expect(page.getByText("Esta propiedad ya no está disponible.", { exact: true })).toBeVisible();
    await expect(summary).toHaveCount(0);
  });

  test(`una fotografía recuperada y la galería usan la misma vista en ${prefix || "la web"}`, async ({ page, request }) => {
    await page.setViewportSize({ width: 440, height: 956 });
    await page.addInitScript(() => {
      window.maiaIPhoneInsets = { top: 61, bottom: 35, left: 14, right: 19, controls: 60 };
    });
    const catalog = await request.get("/api/properties?limit=1");
    const { results: [initial] } = await catalog.json();
    const missing = "/test-photo/missing.svg";
    const recovered = "/test-photo/available.svg";
    let offer = { ...initial, photos: [missing, missing, missing, missing, missing] };
    await page.route("**/test-photo/*", route => route.request().url().endsWith(missing)
      ? route.fulfill({ status: 404 })
      : route.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><rect width="40" height="30" fill="green"/></svg>' }));
    await page.route(/\/api\/properties\?/, route => route.fulfill({ json: { results: [offer], total: 1, next_offset: null } }));
    await page.route(`**/api/properties/${offer.id}`, route => route.fulfill({ json: offer }));

    await page.goto(`${prefix || "/"}#inventario`);
    const card = page.locator("#inventario .property-card");
    await expect(card.getByText("Fotografía por agregar")).toBeVisible();
    offer = { ...offer, photos: [recovered, missing, missing, missing, missing] };
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    const cardPhoto = card.locator("img");
    await expect(cardPhoto).toHaveAttribute("src", recovered);
    await expect.poll(() => cardPhoto.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);

    await card.getByRole("link", { name: "Ver propiedad" }).click();
    const gallery = page.getByRole("region", { name: "Fotografías del inmueble" });
    const cover = gallery.locator(".detail-gallery-cover img");
    await expect(cover).toHaveAttribute("src", recovered);
    await expect.poll(() => cover.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    await expect(gallery.locator(".detail-gallery-preview")).toContainText("Sin foto");
    await gallery.getByRole("button", { name: "Ver las 5 fotos" }).click();
    const viewer = page.locator(".property-viewer");
    await expect(viewer.locator(".property-viewer-header")).toHaveCSS("padding-top", prefix ? "61px" : "8px");
    await expect(viewer.locator(".property-viewer-header")).toHaveCSS("padding-left", prefix ? "14px" : "8px");
    await expect(viewer.locator(".property-viewer-thumbnails")).toHaveCSS("padding-bottom", "8px");
    const clearance = await viewer.evaluate(dialog => {
      const strip = dialog.querySelector(".property-viewer-thumbnails")!;
      const bottom = Math.max(...Array.from(strip.querySelectorAll("button"), button => button.getBoundingClientRect().bottom));
      return dialog.getBoundingClientRect().bottom - bottom;
    });
    expect(clearance).toBeGreaterThanOrEqual(prefix ? 35 + 60 : 8);
    await viewer.getByRole("button", { name: "Foto siguiente" }).click();
    await expect(viewer.getByRole("status").filter({ hasText: "Esta foto no se pudo cargar." })).toBeVisible();
  });

  test(`la tarjeta del inventario conserva el chat y el historial en ${prefix ? "iPhone" : "la web"}`, async ({ page }) => {
    await page.goto(`${prefix || "/"}#inventario`);
    const card = page.locator("#inventario .property-card").first();
    const detail = card.getByRole("link", { name: "Ver propiedad" });
    const href = await detail.getAttribute("href");
    const propertyId = href!.split("/").at(-1);
    const interest = card.getByRole("link", { name: "Me interesa", exact: true });
    await expect(interest).toHaveAttribute("href", `${prefix || "/"}?propiedad=${propertyId}#conversacion`);
    // A ready session can follow the link without leaving the inventory document.
    await page.getByRole("textbox", { name: "Describe la propiedad que buscas" }).fill("Borrador");
    await expect(page.getByRole("button", { name: "Enviar mensaje" })).toBeEnabled();
    const sent = page.waitForResponse(response =>
      response.request().method() === "POST" && response.url().endsWith("/messages"));
    await interest.click();
    const response = await sent;
    expect(response.ok()).toBe(true);
    expect(response.request().postDataJSON()).toMatchObject({ property_id: Number(propertyId) });
    await expect(page).toHaveURL(`${prefix || "/"}#conversacion`);
    await page.goBack();
    await expect(page).toHaveURL(`${prefix || "/"}#inventario`);
    await expect(card).toBeVisible();
    await page.goForward();
    await expect(page.locator(".conversation-active")).toBeVisible();
    await expect(page).toHaveURL(`${prefix || "/"}#conversacion`);
    await expect(page.getByRole("textbox", { name: "Describe la propiedad que buscas" })).toHaveValue("Borrador");
  });
}

test("la tarjeta compacta mantiene su geometría dentro del chat web", async ({ page, request }) => {
  const catalog = await request.get("/api/properties?limit=1");
  const { results: [property] } = await catalog.json();
  const id = "00000000-0000-4000-8000-000000000215";
  await page.addInitScript(conversation => localStorage.setItem("maia-conversation", conversation), id);
  await page.route("**/api/session", route =>
    route.fulfill({ json: { ai_configured: true, csrf_token: "synthetic" } }));
  await page.route(`**/api/conversations/${id}`, route => route.fulfill({ json: {
    id, criteria: {}, appointments: [], structured_reply: true,
    messages: [{ id: 1, role: "assistant", text: "Una opción para ti.", properties: [property], is_error: false }],
  } }));
  await page.goto("/");
  const card = page.locator(".chat-properties .property-card");
  await expect(card.locator(".property-photo")).toHaveCSS("height", "80px");
  await expect(card.getByRole("link", { name: "Ver propiedad" })).toHaveCSS("min-height", "44px");
});

test("la web y el iPhone comparten pantallas con enlaces y márgenes propios", async ({ page }) => {
  await page.setViewportSize({ width: 440, height: 956 });
  await page.route("**/api/session", route =>
    route.fulfill({ json: { ai_configured: true, csrf_token: "synthetic" } }));
  await page.goto("/");
  const menu = page.getByRole("button", { name: "Menú", exact: true });
  await menu.click();
  await expect(page.getByRole("link", { name: "Vende o renta tu propiedad" })).toHaveAttribute("href", "/propietarios");
  await expect(page.locator(".iphone-shell")).toHaveCount(0);
  await expect(page.locator('meta[name="viewport"]')).not.toHaveAttribute("content", /viewport-fit=cover/);

  await page.goto(iosEntry);
  await expect(page.locator('meta[name="viewport"]')).toHaveAttribute("content", /viewport-fit=cover/);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
  await page.evaluate(() => {
    window.maiaIPhoneInsets = { top: 62, bottom: 34, left: 0, right: 0, controls: 60 };
    window.dispatchEvent(new Event("maia:iphone-insets"));
  });
  await expect(page.getByRole("banner")).toHaveCSS("padding-top", "70px");
  const explore = page.getByRole("link", { name: /Explora todas las propiedades/ });
  await expect(explore).toBeInViewport({ ratio: 1 });
  const bounds = await explore.boundingBox();
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(956 - 94);
  await menu.click();
  await expect(page.getByRole("link", { name: "Vende o renta tu propiedad" })).toHaveAttribute("href", `${iosEntry}/propietarios`);
  await expect(page.getByRole("link", { name: "Acceso al equipo" })).toHaveAttribute("href", `${iosEntry}/crm`);
  await page.getByRole("link", { name: "Vende o renta tu propiedad" }).click();
  await expect(page).toHaveURL(`${iosEntry}/propietarios`);
  await expect(page.locator(".iphone-shell")).toBeVisible();
  await expect(page.getByRole("link", { name: "Maia, inicio" })).toHaveAttribute("href", `${iosEntry}#inicio`);
});

for (const { width, height, insets } of [
  { width: 390, height: 844, insets: { top: 47, bottom: 34, left: 0, right: 0, controls: 60 } },
  { width: 320, height: 568, insets: { top: 20, bottom: 0, left: 0, right: 0, controls: 60 } },
  { width: 844, height: 390, insets: { top: 0, bottom: 21, left: 47, right: 47, controls: 60 } },
]) {
  test(`el acceso al inventario cabe en la portada del iPhone a ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.addInitScript(insets => { window.maiaIPhoneInsets = insets; }, insets);
    await page.goto(iosEntry);
    const explore = page.getByRole("link", { name: /Explora todas las propiedades/ });
    await expect(explore).toBeInViewport({ ratio: 1 });
    const link = (await explore.boundingBox())!;
    const chat = (await page.locator(".landing-chat").boundingBox())!;
    const overlap = link.x < chat.x + chat.width && link.x + link.width > chat.x
      && link.y < chat.y + chat.height && link.y + link.height > chat.y;
    expect(overlap).toBe(false);
    expect(link.y + link.height).toBeLessThanOrEqual(height - insets.bottom - insets.controls);
    await explore.click();
    await expect(page.getByRole("heading", { name: "Explora el inventario" })).toBeInViewport();
  });
}

test("la portada de iPhone vuelve arriba al cerrar el teclado que desplazó el documento", async ({ page }) => {
  await page.setViewportSize({ width: 440, height: 956 });
  await page.goto(iosEntry);
  await page.getByRole("textbox", { name: "Describe la propiedad que buscas" }).focus();
  await page.evaluate(() => {
    const viewport = window.visualViewport!;
    Object.defineProperty(viewport, "height", { value: 560, configurable: true });
    viewport.dispatchEvent(new Event("resize"));
    window.scrollTo({ top: 170, behavior: "instant" });
  });
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(170);
  await page.evaluate(() => {
    const viewport = window.visualViewport!;
    Object.defineProperty(viewport, "height", { value: 956, configurable: true });
    viewport.dispatchEvent(new Event("resize"));
  });
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
  await expect(page.getByRole("button", { name: "Menú" })).toBeInViewport();
});

test("el chat de iPhone reserva lugar para los botones y responde al teclado", async ({ page }) => {
  await page.setViewportSize({ width: 440, height: 956 });
  const id = "00000000-0000-4000-8000-000000000214";
  await page.addInitScript(id => {
    localStorage.setItem("maia-conversation", id);
    window.maiaIPhoneInsets = { top: 62, bottom: 34, left: 0, right: 0, controls: 60 };
  }, id);
  await page.route("**/api/session", route =>
    route.fulfill({ json: { ai_configured: true, csrf_token: "synthetic" } }));
  await page.route(`**/api/conversations/${id}`, route => route.fulfill({ json: {
    id, criteria: {}, appointments: [], structured_reply: true,
    messages: [{ id: 1, role: "assistant", text: "¿En qué zona buscas?", properties: [], is_error: false }],
  } }));
  await page.goto(iosEntry);
  const chat = page.locator(".conversation-active");
  const composer = page.getByRole("textbox", { name: "Describe la propiedad que buscas" });
  await expect(chat).toBeVisible();
  await expect(page.getByRole("banner")).toHaveCSS("padding-top", "70px");
  await expect(chat.locator(".conversation-landing")).toHaveCSS("padding-bottom", "102px");

  await composer.focus();
  await page.evaluate(() => {
    const viewport = window.visualViewport!;
    Object.defineProperty(viewport, "height", { value: 560, configurable: true });
    viewport.dispatchEvent(new Event("resize"));
  });
  await expect(chat).toHaveAttribute("data-keyboard-open", "");
  await expect(page.locator("html")).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await expect(page.getByRole("banner")).toBeHidden();
  await expect(chat.locator(".conversation-landing")).toHaveCSS("padding-bottom", "8px");
  const bounds = await composer.boundingBox();
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(560);

  await page.evaluate(() => {
    const viewport = window.visualViewport!;
    Object.defineProperty(viewport, "height", { value: 956, configurable: true });
    viewport.dispatchEvent(new Event("resize"));
    window.maiaIPhoneInsets = { top: 64, bottom: 34, left: 3, right: 5, controls: 60 };
    window.dispatchEvent(new Event("maia:iphone-insets"));
    window.dispatchEvent(new Event("maia:iphone-insets"));
  });
  await expect(chat).not.toHaveAttribute("data-keyboard-open", "");
  await expect(page.getByRole("banner")).toHaveCSS("padding-top", "72px");
  await expect(chat.locator(".conversation-landing")).toHaveCSS("padding-bottom", "102px");
  await expect(page.locator("body")).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await expect(composer).toBeInViewport({ ratio: 1 });
});
