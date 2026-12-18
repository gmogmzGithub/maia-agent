import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const families = [
  { kind: "Casa", operation: "Preventa", subtype: "Casa de ciudad", rooms: "3" },
  { kind: "Local Comercial", operation: "Renta", subtype: "", rooms: "0" },
  { kind: "Nave industrial", operation: "Venta", subtype: "", rooms: "0" },
  { kind: "Rancho", operation: "Venta", subtype: "", rooms: "1" },
];

async function enter(page: Page, email: string) {
  await page.goto("/propietarios");
  await page.getByRole("button", { name: "Iniciar sesión", exact: true }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill("only-for-maia-e2e");
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
}

function continueButton(page: Page) {
  return page.getByRole("button", { name: /^Continuar/ });
}

function confirmLocation(page: Page) {
  return page.getByRole("button", { name: /^Confirmar ubicación y continuar/ });
}

function photoCount(page: Page, count: number) {
  return page.getByText(`${count} fotos guardadas`, { exact: true });
}

async function addPhotos(page: Page, first: number, count: number) {
  const pngs = await page.evaluate(({ first, count }) => {
    const canvas = document.createElement("canvas");
    canvas.width = 800;
    canvas.height = 600;
    const drawing = canvas.getContext("2d")!;
    return Array.from({ length: count }, (_, index) => {
      drawing.fillStyle = `hsl(${(first + index) * 40}, 65%, 45%)`;
      drawing.fillRect(0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/png").split(",")[1];
    });
  }, { first, count });
  await page.getByLabel("Seleccionar archivos de fotos").setInputFiles(pngs.map((png, index) => ({
    name: `foto-${first + index}.png`, mimeType: "image/png", buffer: Buffer.from(png, "base64"),
  })));
  await expect(photoCount(page, first + count - 1)).toBeVisible({ timeout: 15_000 });
}

test("el formulario conserva datos y fotos de cuatro familias y permite enviar una solicitud retomada", async ({ browser, baseURL }) => {
  test.setTimeout(120_000);
  const initial = await browser.newContext({ baseURL });
  const resumed = await browser.newContext({ baseURL });
  const other = await browser.newContext({ baseURL });
  try {
    for (const context of [initial, resumed, other]) {
      context.setDefaultTimeout(10_000);
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const page = await initial.newPage();
    await enter(page, "owner@maia-e2e.invalid");
    const suffix = randomUUID().slice(0, 8);
    const drafts = families.map((family, index) => ({
      ...family, title: `${family.kind} ${suffix}`, address: `Dirección de prueba ${index + 10}`,
      price: 245000 + index * 1000, photos: index === 0 ? 4 : 1,
    }));

    for (const draft of drafts) {
      await page.getByRole("button", { name: /Subir mi propiedad/ }).click();
      await page.getByLabel(/^Operación/).selectOption({ label: draft.operation });
      await page.getByLabel("Tipo de inmueble").selectOption({ label: draft.kind });
      if (draft.subtype) await page.getByLabel("Subtipo").selectOption({ label: draft.subtype });
      await continueButton(page).click();
      await expect(page.getByText(/Puedes completar la dirección manualmente/).first()).toBeVisible();
      await page.getByRole("combobox", { name: "Busca la dirección de tu inmueble" }).fill(draft.address);
      await page.getByLabel(/^Estado/).selectOption({ label: "Jalisco" });
      await page.getByLabel("Municipio", { exact: true }).fill("Zapopan");
      await page.getByLabel("Colonia", { exact: true }).fill("Centro");
      await confirmLocation(page).click();
      await page.getByLabel("Recámaras").fill(draft.rooms);
      await page.getByLabel("Título de tu inmueble").fill(draft.title);
      await page.getByLabel("Precio solicitado").fill(String(draft.price));
      await page.getByRole("textbox", { name: /^Descripción/ }).fill(`Descripción de ${draft.title}`);
      await continueButton(page).click();
      await addPhotos(page, 1, draft.photos);
      await page.getByRole("button", { name: "Guardar y salir" }).click();
      await expect(page.getByRole("status").filter({ hasText: "Tu borrador está guardado" })).toBeVisible();
    }

    await page.getByRole("button", { name: "Salir", exact: true }).click();
    await expect(page.getByRole("button", { name: "Iniciar sesión", exact: true })).toBeVisible();
    const stranger = await other.newPage();
    await enter(stranger, "other@maia-e2e.invalid");
    const returning = await resumed.newPage();
    await enter(returning, "owner@maia-e2e.invalid");

    for (const [index, draft] of [...drafts].reverse().entries()) {
      await expect(stranger.getByRole("button", { name: new RegExp(draft.title) })).toHaveCount(0);
      await returning.getByRole("button", { name: new RegExp(draft.title) }).click();
      await expect(returning.getByLabel("Operación").locator("option:checked")).toHaveText(draft.operation);
      await expect(returning.getByLabel("Tipo de inmueble").locator("option:checked")).toHaveText(draft.kind);
      if (draft.subtype) await expect(returning.getByLabel("Subtipo")).toHaveValue(draft.subtype);
      await continueButton(returning).click();
      await expect(returning.getByRole("combobox", { name: "Busca la dirección de tu inmueble" })).toHaveValue(draft.address);
      await expect(returning.getByLabel("Municipio", { exact: true })).toHaveValue("Zapopan");
      await expect(returning.getByLabel("Colonia", { exact: true })).toHaveValue("Centro");
      await confirmLocation(returning).click();
      await expect(returning.getByLabel("Recámaras")).toHaveValue(draft.rooms);
      await expect(returning.getByLabel("Precio solicitado")).toHaveValue(draft.price.toLocaleString("en-US"));
      await expect(returning.getByRole("textbox", { name: /^Descripción/ })).toHaveValue(`Descripción de ${draft.title}`);
      await continueButton(returning).click();
      await expect(photoCount(returning, draft.photos)).toBeVisible();
      const firstPhoto = returning.getByRole("img", { name: "Foto 1 del inmueble" });
      await expect(firstPhoto).toBeVisible();
      const photoUrl = await firstPhoto.getAttribute("src");
      expect(photoUrl).toBeTruthy();
      expect((await returning.request.get(photoUrl!)).status()).toBe(200);
      expect((await stranger.request.get(photoUrl!)).status()).toBe(404);

      if (index < drafts.length - 1) {
        await returning.getByRole("button", { name: "Guardar y salir" }).click();
        await expect(returning.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
      }
    }

    await continueButton(returning).click();
    const error = returning.getByRole("dialog");
    await expect(error.getByText(/Agrega entre 5 y 20 fotos/)).toBeVisible();
    await error.getByRole("button", { name: "Entendido" }).click();
    await addPhotos(returning, 5, 1);
    await continueButton(returning).click();
    await returning.getByLabel("Jardín privado", { exact: true }).check();
    await returning.getByLabel("Estado de conservación").selectOption({ label: "Bueno" });
    await continueButton(returning).click();
    await expect(returning.getByRole("heading", { name: "Revisa tu solicitud" })).toBeVisible();
    await expect(returning.getByRole("heading", { name: drafts[0].title })).toBeVisible();
    await returning.getByLabel("Tu nombre", { exact: true }).fill("Propietario de prueba");
    await returning.getByLabel("Confirmo que el teléfono de mi cuenta está bien escrito").check();
    const submission = returning.waitForResponse(response =>
      /\/api\/capture\/requests\/[^/]+$/.test(response.url()) && response.request().method() === "POST"
      && response.request().postDataJSON().action === "submit",
    );
    await returning.getByRole("button", { name: "Enviar a revisión" }).click();
    const sent = await submission;
    expect(sent.ok()).toBeTruthy();
    expect(await sent.json()).toMatchObject({
      status: "submitted", property_id: null,
      data: { title: drafts[0].title, operation: "sale", is_presale: true, condition: "Bueno", amenities: ["Jardín privado"] },
    });
    await expect(returning.getByRole("status").filter({ hasText: "Recibimos tu propiedad" })).toBeVisible();
  } finally {
    await Promise.all([initial.close(), resumed.close(), other.close()]);
  }
});

test("dos sesiones no sobrescriben un borrador y la edición local se recupera al recargar", async ({ browser, baseURL }) => {
  const first = await browser.newContext({ baseURL });
  const second = await browser.newContext({ baseURL });
  try {
    for (const context of [first, second]) {
      context.setDefaultTimeout(10_000);
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const writer = await first.newPage();
    const stale = await second.newPage();
    await enter(writer, "owner@maia-e2e.invalid");
    await enter(stale, "owner@maia-e2e.invalid");

    const title = `Borrador concurrente ${randomUUID().slice(0, 8)}`;
    const session = await writer.request.get("/api/session");
    expect(session.ok()).toBeTruthy();
    const created = await writer.request.post("/api/capture/requests", {
      headers: { "X-CSRFToken": (await session.json()).csrf_token },
      data: { id: randomUUID(), revision: 0, data: {
        title, description: "Descripción inicial", price: "245000", state: "Jalisco",
        municipality: "Zapopan", neighborhood: "Centro", private_address: "Dirección de prueba 45",
      } },
    });
    expect(created.ok()).toBeTruthy();
    const draft = await created.json();

    for (const page of [writer, stale]) {
      await page.getByRole("button", { name: new RegExp(title) }).click();
      await continueButton(page).click();
      await confirmLocation(page).click();
      await expect(page.getByLabel("Precio solicitado")).toHaveValue("245,000");
    }

    async function save(page: Page, revision: number, expectedStatus: number) {
      const result = page.waitForResponse(response =>
        new URL(response.url()).pathname === "/api/capture/requests"
        && response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Guardar y salir" }).click();
      const response = await result;
      expect(response.request().postDataJSON()).toMatchObject({ id: draft.id, revision });
      expect(response.status()).toBe(expectedStatus);
      return response.json();
    }

    const localDescription = "Descripción que solo edité en la segunda sesión";
    const price = stale.getByLabel("Precio solicitado");
    const description = stale.getByRole("textbox", { name: /^Descripción/ });
    await price.fill("285000");
    await description.fill(localDescription);
    await writer.getByLabel("Precio solicitado").fill("260000");
    const firstSave = await save(writer, draft.revision, 200);
    await expect(writer.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();

    await save(stale, draft.revision, 422);
    await expect(stale.getByRole("dialog").getByText(/La solicitud cambió/)).toBeVisible();
    await expect(price).toHaveValue("285,000");
    await expect(description).toHaveValue(localDescription);

    await stale.reload();
    await continueButton(stale).click();
    await confirmLocation(stale).click();
    await expect(price).toHaveValue("285,000");
    await expect(description).toHaveValue(localDescription);
    await save(stale, draft.revision, 422);
    await stale.getByRole("dialog").getByRole("button", { name: "Entendido" }).click();

    const serverDraft = await writer.request.get(`/api/capture/requests/${draft.id}`);
    expect(serverDraft.ok()).toBeTruthy();
    const current = await serverDraft.json();
    expect(current.revision).toBe(firstSave.revision);
    expect(Number(current.data.price)).toBe(260000);
    expect(current.data.description).toBe("Descripción inicial");

    await stale.getByRole("button", { name: "Actualizar", exact: true }).click();
    await continueButton(stale).click();
    await confirmLocation(stale).click();
    await expect(price).toHaveValue("260,000");
    await description.fill(localDescription);
    const merged = await save(stale, firstSave.revision, 200);
    expect(Number(merged.data.price)).toBe(260000);
    expect(merged.data.description).toBe(localDescription);
  } finally {
    await Promise.all([first.close(), second.close()]);
  }
});
