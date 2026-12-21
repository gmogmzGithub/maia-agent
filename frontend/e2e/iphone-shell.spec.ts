import { expect, test } from "@playwright/test";

for (const prefix of ["", "/iphone"]) {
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
}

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

  await page.goto("/iphone");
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
  await expect(page.getByRole("link", { name: "Vende o renta tu propiedad" })).toHaveAttribute("href", "/iphone/propietarios");
  await expect(page.getByRole("link", { name: "Acceso al equipo" })).toHaveAttribute("href", "/iphone/crm");
  await page.getByRole("link", { name: "Vende o renta tu propiedad" }).click();
  await expect(page).toHaveURL(/\/iphone\/propietarios$/);
  await expect(page.locator(".iphone-shell")).toBeVisible();
  await expect(page.getByRole("link", { name: "Maia, inicio" })).toHaveAttribute("href", "/iphone#inicio");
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
  await page.goto("/iphone");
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
