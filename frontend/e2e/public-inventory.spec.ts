import { expect, test, type APIRequestContext, type APIResponse, type Page } from "@playwright/test";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { django } from "./lab";

const listing = "/propiedades/casas-en-zapopan";

test("el selector de tipo agrupa las ofertas disponibles y vuelve a todos los tipos", async ({ page }) => {
  await page.goto("/#inventario");
  const inventory = page.locator("#inventario");
  const type = inventory.getByRole("combobox", { name: "Tipo", exact: true });
  const rural = type.locator('optgroup[label="Rural"]');
  await expect(type.locator('optgroup[label="Residencial"]')
    .getByRole("option", { name: "Casa", exact: true })).toBeAttached();
  await expect(rural).toHaveCount(0);

  const offer = Number(django(
    'from datalayer.models import Property; '
    + 'print(Property.objects.create(title="Rancho E2E", operation="sale", kind="ranch", '
    + 'municipality="Tepatitlán de Morelos", state="Jalisco", price=100, published=True).pk)',
  ));
  try {
    await expect(rural.getByRole("option", { name: "Rancho", exact: true })).toBeAttached();
    await type.selectOption({ label: "Rancho" });
    await inventory.getByRole("button", { name: "Buscar" }).click();
    await expect(inventory.getByRole("link", { name: "Rancho E2E", exact: true })).toBeVisible();

    const reset = page.waitForResponse((response) => {
      const { pathname, searchParams } = new URL(response.url());
      return pathname === "/api/properties" && response.ok() && !searchParams.has("kind");
    });
    django(`from datalayer.models import Property; Property.objects.filter(pk=${offer}).update(published=False)`);
    await expect(rural).toHaveCount(0);
    await expect(type).toHaveValue("");
    await reset;
  } finally {
    django(`from datalayer.models import Property; Property.objects.filter(pk=${offer}).update(published=False)`);
  }
});

test("el selector incorpora municipios publicados y limpia el filtro al quedar sin ofertas", async ({ page }) => {
  await page.goto("/#inventario");
  const inventory = page.locator("#inventario");
  const municipality = inventory.getByRole("combobox", { name: "Municipio" });
  const all = municipality.getByRole("option", { name: "Todo México", exact: true });
  const city = "Municipio E2E";
  const first = municipality.getByRole("option", { name: `${city}, Coahuila`, exact: true });
  const second = municipality.getByRole("option", { name: `${city}, Aguascalientes`, exact: true });
  await expect(all).toBeAttached();
  await expect(first).toHaveCount(0);
  await expect(municipality.locator('optgroup[label="Zona metropolitana de Guadalajara"]')
    .getByRole("option", { name: "Zapopan, Jalisco", exact: true })).toBeAttached();

  const [firstOffer, secondOffer] = django(
    'from datalayer.models import Property; '
    + `print(*[Property.objects.create(title=state, operation="sale", kind="house", municipality="${city}", `
    + 'state=state, neighborhood="Centro", price=100, published=True).pk '
    + 'for state in ("Coahuila", "Aguascalientes")])',
  ).split(" ").map(Number);
  try {
    const coahuila = municipality.locator('optgroup[label="Coahuila"]');
    await expect(coahuila.getByRole("option", { name: `${city}, Coahuila`, exact: true })).toBeAttached();
    await expect(municipality.locator('optgroup[label="Aguascalientes"]')
      .getByRole("option", { name: `${city}, Aguascalientes`, exact: true })).toBeAttached();
    await municipality.selectOption({ label: `${city}, Coahuila` });
    await inventory.getByRole("button", { name: "Buscar" }).click();
    await expect(inventory.getByRole("link", { name: "Coahuila", exact: true })).toBeVisible();
    await expect(inventory.getByRole("link", { name: "Aguascalientes", exact: true })).toHaveCount(0);

    const reset = page.waitForResponse((response) => {
      const { pathname, searchParams } = new URL(response.url());
      return pathname === "/api/properties" && response.ok() && !searchParams.has("municipality");
    });
    django(`from datalayer.models import Property; Property.objects.filter(pk=${firstOffer}).update(published=False)`);
    await expect(first).toHaveCount(0);
    await expect(coahuila).toHaveCount(0);
    await expect(municipality).toHaveValue("");
    await reset;
    await expect(municipality.getByRole("option", { name: city, exact: true })).toBeAttached();
  } finally {
    django(
      `from datalayer.models import Property; Property.objects.filter(pk__in=[${firstOffer}, ${secondOffer}]).update(published=False)`,
    );
  }
});

test("la navegación y los formularios principales caben en un móvil estrecho", async ({ browser, baseURL }) => {
  const mobile = await browser.newContext({ baseURL, viewport: { width: 320, height: 700 }, hasTouch: true });
  try {
    const page = await mobile.newPage();
    for (const path of ["/", listing, "/propietarios", "/crm"]) {
      await page.goto(path);
      await expect.poll(() => page.evaluate(() =>
        document.documentElement.scrollWidth <= document.documentElement.clientWidth,
      )).toBe(true);
    }
    await expect(page.getByRole("textbox", { name: "Email" })).toHaveCSS("font-size", "16px");
    await page.goto("/");
    const menu = page.getByRole("button", { name: "Menú", exact: true });
    const nav = page.getByRole("navigation", { name: "Navegación principal" });
    await expect(menu).toHaveAttribute("aria-expanded", "false");
    await menu.tap();
    await expect(nav).toBeVisible();
    await nav.getByRole("link", { name: "Crear cuenta" }).tap();
    await expect(page).toHaveURL(/\/propietarios(?:\?|$)/);
    await expect(menu).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("button", { name: "Crear cuenta y continuar" })).toBeVisible();
    await expect(page.getByRole("textbox", { name: "Email" })).toHaveCSS("font-size", "16px");
  } finally {
    await mobile.close();
  }
});

async function json(response: APIResponse) {
  expect(response.ok(), `${response.status()} ${response.url()} ${await response.text()}`).toBeTruthy();
  return response.json();
}

async function findListingLink(page: Page, title: string) {
  const link = page.getByRole("link", { name: title, exact: true });
  const next = page.getByRole("link", { name: "Página siguiente", exact: true });
  while (!await link.count() && await next.count()) await next.click();
  await expect(link).toBeVisible();
  return link;
}

async function staffInventory(request: APIRequestContext) {
  const session = await json(await request.get("/api/session"));
  const login = await json(await request.post("/api/auth/login", {
    headers: { "X-CSRFToken": session.csrf_token },
    data: { email: "admin@maia-e2e.invalid", password: "only-for-maia-e2e" },
  }));
  const headers = { "X-CSRFToken": login.csrf_token };
  async function property(
    title: string, municipality: string, published: boolean,
    { price = "2450000", bedrooms }: { price?: string; bedrooms?: number } = {},
  ) {
    return json(await request.post("/api/crm/properties", {
      headers,
      data: {
        title, municipality, published, kind: "house", operation: "sale",
        neighborhood: "Centro", price, bedrooms, internal_notes: "Nota privada I1",
      },
    }));
  }
  async function withdraw(id: number) {
    const path = `/api/crm/properties/${id}/result`;
    const { source } = await json(await request.get(path));
    return json(await request.post(path, {
      headers, data: { action: "withdraw", reason: "Retirada sintética I1", source },
    }));
  }
  return { property, withdraw };
}

test("la ficha enlazada desde Zapopan se puede leer sin JavaScript", async ({ browser, baseURL, request }) => {
  const { property } = await staffInventory(request);
  const zapopan = await property("Casa I1 en Zapopan", "Zapopan", true, { bedrooms: 2 });
  const elsewhere = await property("Casa I1 en Tonalá", "Tonalá", true);
  const draft = await property("Borrador I1 en Zapopan", "Zapopan", false);
  const reader = await browser.newContext({ baseURL, javaScriptEnabled: false });
  try {
    const page = await reader.newPage();
    const home = await page.goto("/");
    expect(home?.status()).toBe(200);
    const discovery = page.getByRole("link", { name: "Casas en Zapopan", exact: true });
    await expect(discovery).toBeVisible();
    await discovery.click();
    await expect(page).toHaveURL(new URL(listing, baseURL!).href);
    await expect(page.getByRole("heading", { name: "Casas en Zapopan", level: 1 })).toBeVisible();
    await expect(page.getByRole("link", { name: elsewhere.title, exact: true })).toHaveCount(0);
    await expect(page.getByRole("link", { name: draft.title, exact: true })).toHaveCount(0);
    const link = await findListingLink(page, zapopan.title);
    const detail = `/propiedades/${zapopan.id}`;
    await expect(link).toHaveAttribute("href", detail);
    await link.click();
    await expect(page).toHaveURL(new URL(detail, baseURL!).href);
    await expect(page.getByRole("heading", { name: zapopan.title, level: 1 })).toBeVisible();
    await expect(page.getByText("Centro, Zapopan", { exact: true })).toBeVisible();
    const summary = page.getByRole("region", { name: "Resumen del inmueble" });
    await expect(summary.getByText("En venta", { exact: true })).toBeVisible();
    await expect(summary.getByText("$2,450,000", { exact: true })).toBeVisible();
    expect(await page.content()).not.toContain("Nota privada I1");
    expect((await page.goto(`/propiedades/${draft.id}`))?.status()).toBe(404);
  } finally {
    await reader.close();
  }
});

test("la retirada elimina la ficha abierta, su URL pública y su entrada del sitemap", async ({
  browser, baseURL, request,
}) => {
  const { property, withdraw } = await staffInventory(request);
  const published = await property("Casa I1 que se retira", "Zapopan", true, { price: "11500" });
  const elsewhere = await property("Casa I1 vigente en otro municipio", "Tonalá", true);
  const draft = await property("Casa I1 que sigue en borrador", "Zapopan", false);
  const path = (id: number) => `/propiedades/${id}`;
  const sitemapEntry = (id: number) => `<loc>${baseURL}${path(id)}</loc>`;
  const reader = await browser.newContext({ baseURL });
  try {
    async function discoveryDocument(path: string, contentType: string) {
      const document = await reader.request.get(path);
      const metadata = await reader.request.fetch(path, { method: "HEAD" });
      for (const response of [document, metadata]) {
        expect(response.status()).toBe(200);
        expect(response.headers()["content-type"]).toBe(contentType);
        expect(response.headers()["cache-control"]).toBe("private, no-store");
        expect(response.headers()["set-cookie"]).toBeUndefined();
      }
      expect((await metadata.body()).length).toBe(0);
      return document.text();
    }
    async function sitemap() {
      const xml = "application/xml; charset=utf-8";
      const publicDocument = await discoveryDocument("/sitemap.xml", xml);
      expect(await discoveryDocument("/api/sitemap.xml", xml)).toBe(publicDocument);
      return publicDocument;
    }
    const first = await sitemap();
    expect(first).toContain(`<loc>${baseURL}${listing}</loc>`);
    expect(first).toContain(sitemapEntry(published.id));
    expect(first).toContain(sitemapEntry(elsewhere.id));
    expect(first).not.toContain(sitemapEntry(draft.id));
    const text = "text/plain; charset=utf-8";
    const robots = await discoveryDocument("/robots.txt", text);
    expect(robots).toContain(`Sitemap: ${baseURL}/sitemap.xml`);
    expect(await discoveryDocument("/api/robots.txt", text)).toBe(robots);
    expect(await (await reader.request.get(listing)).text()).toContain(published.title);

    const page = await reader.newPage();
    expect((await page.goto(path(published.id)))?.status()).toBe(200);
    await expect(page.getByRole("heading", { name: published.title, exact: true })).toBeVisible();
    let newLoads = 0;
    page.on("load", () => newLoads++);
    await withdraw(published.id);
    await expect(page.getByText("Esta propiedad ya no está disponible.", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: published.title, exact: true })).toHaveCount(0);
    expect(newLoads).toBe(0);

    const removed = await reader.request.get(path(published.id));
    expect(removed.status()).toBe(404);
    expect(await removed.text()).not.toContain(published.title);
    const catalog = await reader.request.get(listing);
    expect(catalog.status()).toBe(200);
    expect(await catalog.text()).not.toContain(published.title);
    const current = await sitemap();
    expect(current).toContain(sitemapEntry(elsewhere.id));
    expect(current).not.toContain(sitemapEntry(published.id));
  } finally {
    await reader.close();
  }
});

test("otro cliente MCP descubre las herramientas y refina conservando los filtros", async ({
  baseURL, browser, request,
}) => {
  const { property, withdraw } = await staffInventory(request);
  const price = "2350000";
  const three = await property("Casa I2 de tres recámaras", "Zapopan", true, { price, bedrooms: 3 });
  const four = await property("Casa I2 de cuatro recámaras", "Zapopan", true, { price, bedrooms: 4 });
  const unknown = await property("Casa I2 con recámaras por confirmar", "Zapopan", true, { price });
  const two = await property("Casa I2 de dos recámaras", "Zapopan", true, { price, bedrooms: 2 });
  const draft = await property("Casa I2 en borrador", "Zapopan", false, { price, bedrooms: 3 });
  const reader = await browser.newContext({ baseURL });
  const client = new Client({ name: "lector-independiente", version: "1.0.0" });
  try {
    await client.connect(new StreamableHTTPClientTransport(new URL("/mcp", baseURL)));
    const { tools } = await client.listTools();
    expect(tools.map(tool => tool.name).sort()).toEqual(["buscar_propiedades", "consultar_ficha"]);
    expect(tools.every(tool => tool.annotations?.readOnlyHint)).toBe(true);
    const filters = {
      municipality: "Zapopan", operation: "sale", currency: "MXN", kind: "house",
      min_price: Number(price), max_price: Number(price),
    };
    const link = (id: number) => `${baseURL}/propiedades/${id}`;
    async function search(criteria: Record<string, string | number | boolean>) {
      const args = { ...filters, ...criteria };
      const query = new URLSearchParams(Object.entries(args).map(([key, value]) => [key, String(value)]));
      const catalog = await json(await reader.request.get(`/api/properties?${query}`));
      const tool = await client.callTool({ name: "buscar_propiedades", arguments: args });
      expect(tool.isError).toBeFalsy();
      expect(tool.structuredContent).toEqual({
        ...catalog,
        results: catalog.results.map((row: { id: number }) => ({ ...row, url: link(row.id) })),
      });
      return catalog;
    }

    const first = await search({});
    const ids = (page: typeof first) => page.results.map((row: { id: number }) => row.id);
    expect(ids(first)).toHaveLength(3);
    expect(first.next_offset).toBe(3);
    const next = await search({ offset: first.next_offset });
    expect([...ids(first), ...ids(next)]).toEqual(expect.arrayContaining([
      two.id, three.id, four.id, unknown.id,
    ]));
    const refined = await search({ min_bedrooms: 3 });
    expect(ids(refined)).toEqual([three.id, four.id, unknown.id]);
    expect(refined.results[2].unconfirmed).toContain("bedrooms");
    expect(ids(await search({ min_bedrooms: 3, verified_only: true }))).toEqual([three.id, four.id]);
    expect(ids(await search({ municipality: "Municipio sin coincidencias I2" }))).toEqual([]);

    const detail = await client.callTool({ name: "consultar_ficha", arguments: { id: three.id } });
    expect(detail.isError).toBeFalsy();
    expect(detail.structuredContent).toEqual({
      ...await json(await reader.request.get(`/api/properties/${three.id}`)), url: link(three.id),
    });
    await withdraw(three.id);
    for (const id of [three.id, draft.id]) {
      const unavailable = await client.callTool({ name: "consultar_ficha", arguments: { id } });
      expect(unavailable.isError).toBe(true);
      expect(unavailable.structuredContent).toEqual({ error: "no_disponible" });
      expect((await reader.request.get(link(id))).status()).toBe(404);
    }
    expect(ids(await search({ min_bedrooms: 3, verified_only: true }))).toEqual([four.id]);
  } finally {
    await client.close();
    await reader.close();
  }
});

test("HTML, catálogo y MCP ocultan el importe y consultar no inicia seguimiento", async ({
  baseURL, browser,
}) => {
  function commercialEffects() {
    return JSON.parse(django(
      "from datalayer.models import Prospect, Conversation, FollowupCycle, FollowupAttempt, Notification, CaptureDelivery, WhatsAppDelivery; "
        + "print([model.objects.count() for model in (Prospect, Conversation, FollowupCycle, FollowupAttempt, Notification, CaptureDelivery, WhatsAppDelivery)])",
    ));
  }

  const reader = await browser.newContext({ baseURL, javaScriptEnabled: false });
  const client = new Client({ name: "lector-privacidad", version: "1.0.0" });
  const title = "Casa I3 con precio por consultar";
  const privateFields = [/987[,.]?654[,.]?321/, "Nota interna exclusiva I3", "Dirección exacta reservada I3"];
  try {
    const before = commercialEffects();
    await client.connect(new StreamableHTTPClientTransport(new URL("/mcp", baseURL)));
    const page = await reader.newPage();
    await page.goto(listing);
    const link = await findListingLink(page, title);
    const property = await link.getAttribute("href");
    for (const value of privateFields) expect(await page.content()).not.toMatch(value);
    await link.click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await expect(page.getByRole("region", { name: "Resumen del inmueble" })
      .getByText("Precio por consultar", { exact: true })).toBeVisible();
    for (const value of privateFields) expect(await page.content()).not.toMatch(value);

    const id = Number(property?.split("/").at(-1));
    const catalog = await json(await reader.request.get(`/api/properties/${id}`));
    expect(catalog).toMatchObject({ id, price: null, currency: null, public_address: "",
      public_location: { latitude: 20.67, longitude: -103.35, approximate: true },
      details: { amenities: ["Patio"] },
    });
    const tool = await client.callTool({ name: "consultar_ficha", arguments: { id } });
    expect(tool.structuredContent).toEqual({ ...catalog, url: `${baseURL}${property}` });
    for (const value of privateFields) expect(JSON.stringify(tool)).not.toMatch(value);

    const args = { municipality: "Zapopan", operation: "sale", kind: "house", max_price: 999999999 };
    const filtered = await client.callTool({ name: "buscar_propiedades", arguments: args });
    expect(filtered.isError).toBeFalsy();
    const filteredRows = (filtered.structuredContent as { results: { id: number }[] }).results;
    expect(filteredRows.map(row => row.id)).not.toContain(id);
    const disallowedOrigin = await reader.request.post("/mcp", {
      headers: { Origin: "https://otro-origen.invalid" },
    });
    expect(disallowedOrigin.status()).toBe(403);
    expect(await reader.cookies()).toEqual([]);
    expect(commercialEffects()).toEqual(before);
  } finally {
    await client.close();
    await reader.close();
  }
});
