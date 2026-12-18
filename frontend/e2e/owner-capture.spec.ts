import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type BrowserContext } from "@playwright/test";

const password = "only-for-maia-e2e";
const ownerEmail = "owner@maia-e2e.invalid";
const otherEmail = "other@maia-e2e.invalid";
const adminEmail = "admin@maia-e2e.invalid";
const advisorEmail = "advisor@maia-e2e.invalid";
const image = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAFAAAAA8CAIAAAB+RarbAAAAeUlEQVR4nOXOQQEAIBCAMCSIwUxifFucD5Zga59LicRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjMRIjL8D0x5rcAFoHoOcsgAAAABJRU5ErkJggg==",
  "base64",
);

async function json(response: APIResponse) {
  expect(response.ok(), `${response.status()} ${response.url()} ${await response.text()}`).toBeTruthy();
  return response.json();
}

async function session(context: BrowserContext, email: string, staff = false) {
  const csrf = await json(await context.request.get("/api/session"));
  const login = await json(await context.request.post(staff ? "/api/auth/login" : "/api/capture/account", {
    headers: { "X-CSRFToken": csrf.csrf_token },
    data: { action: "login", email, password },
  }));
  return { "X-CSRFToken": login.csrf_token };
}

type Delivery = { subject: string; audience: string; channel: string; status: string };

test("propietario y CRM avanzan de captación a publicación sin recargar", async ({ browser, baseURL }) => {
  const owner = await browser.newContext({ baseURL });
  const crm = await browser.newContext({ baseURL });
  const other = await browser.newContext({ baseURL });
  const advisor = await browser.newContext({ baseURL });
  try {
    for (const context of [owner, crm, other, advisor]) {
      await context.route("**/*", route => {
        const origin = new URL(route.request().url()).origin;
        return origin === baseURL ? route.continue() : route.abort();
      });
    }
    const ownerHeaders = await session(owner, ownerEmail);
    const crmHeaders = await session(crm, adminEmail, true);
    await session(other, otherEmail);
    await session(advisor, advisorEmail, true);

    const customer = await owner.newPage();
    const staff = await crm.newPage();
    await customer.goto("/propietarios");
    await staff.goto("/crm");
    await staff.getByRole("button", { name: "Solicitudes de captación", exact: true }).click();
    let fullPageLoads = 0;
    customer.on("load", () => fullPageLoads++);
    staff.on("load", () => fullPageLoads++);
    const captureTitle = `Casa E2E ${randomUUID().slice(0, 8)}`;
    let capture = await json(await owner.request.post("/api/capture/requests", {
      headers: ownerHeaders,
      data: {
        id: randomUUID(),
        revision: 0,
        data: {
          name: "Propietario E2E", municipality: "Zapopan", neighborhood: "Centro",
          private_address: "Domicilio privado E2E 123", title: captureTitle,
          operation: "sale", price: "123000",
          latitude: 20.67, longitude: -103.35, phone_confirmed: true,
        },
      },
    }));
    const capturePath = `/api/capture/requests/${capture.id}`;
    const crmPath = `/api/crm/captures/${capture.id}`;
    for (let index = 0; index < 5; index++) {
      capture = await json(await owner.request.post(`${capturePath}/upload`, {
        headers: ownerHeaders,
        multipart: {
          kind: "photo", request_id: randomUUID(), revision: String(capture.revision),
          file: { name: `foto-${index}.png`, mimeType: "image/png", buffer: image },
        },
      }));
    }
    expect((await other.request.get(capturePath)).status()).toBe(404);
    await json(await owner.request.post(capturePath, {
      headers: ownerHeaders,
      data: { action: "submit", revision: capture.revision },
    }));

    await expect(staff.getByRole("button", { name: "Solicitudes de captación: 1 pendientes" })).toBeVisible();
    await staff.getByText(captureTitle, { exact: true }).click();
    await staff.getByLabel("Verifiqué al propietario o representante y el inmueble").check();
    await staff.getByRole("button", { name: "Solo aprobar" }).click();
    await customer.getByRole("button", { name: new RegExp(`${captureTitle}.*Revisar acuerdo`) }).click();
    await expect(customer.getByRole("button", { name: "Aceptar exclusividad", exact: true })).toBeDisabled();

    const approved = await json(await owner.request.get(capturePath));
    expect(approved.agreement).toBeNull();
    expect((await other.request.get(`${capturePath}/contract`)).status()).toBe(404);
    expect((await other.request.get(`/api/properties/${approved.property_id}`)).status()).toBe(404);
    const catalogPath = "/api/properties?operation=sale";
    const initialCatalog = await json(await other.request.get(catalogPath));
    expect(initialCatalog.results).not.toContainEqual(expect.objectContaining({ title: captureTitle }));
    const publish = staff.getByRole("button", { name: "Publicar inmueble", exact: true }).first();
    await expect(publish).toBeHidden();
    await staff.getByRole("tab", { name: /^Por atender/ }).click();
    const ready = staff.getByRole("tabpanel", { name: /^Por atender/ })
      .getByRole("button", { name: new RegExp(`${captureTitle}.*Lista para publicar`) });
    await expect(ready).toBeHidden();

    const consent = customer.getByLabel(/He leído y acepto el contrato/);
    const accept = customer.getByRole("button", { name: "Aceptar exclusividad", exact: true });
    await consent.check();
    // Keep the owner's last read visible until the stale acceptance reaches the server.
    const detailUrl = `${baseURL}${capturePath}`;
    await customer.route(detailUrl, route => route.request().method() === "GET"
      ? route.fulfill({ json: approved })
      : route.fallback());
    const corrected = await json(await crm.request.post(crmPath, {
      headers: crmHeaders,
      data: { action: "update", revision: approved.revision, data: { ...approved.data, price: "127500" } },
    }));
    await json(await crm.request.post(crmPath, {
      headers: crmHeaders,
      data: { action: "approve", revision: corrected.revision, representation_verified: true },
    }));

    const rejectedResponse = customer.waitForResponse(r => r.url().endsWith(capturePath) && r.request().method() === "POST");
    await accept.click();
    const rejected = await rejectedResponse;
    expect(rejected.request().postDataJSON().revision).toBe(approved.revision);
    expect(rejected.status()).toBe(422);
    const conflict = customer.getByRole("dialog", { name: "No pudimos continuar" });
    await expect(conflict.getByText(/La solicitud cambió/)).toBeVisible();
    const afterRejection = await json(await owner.request.get(capturePath));
    expect(afterRejection).toMatchObject({ status: "approved", agreement: null });
    await expect(ready).toBeHidden();
    expect((await other.request.get(`/api/properties/${approved.property_id}`)).status()).toBe(404);
    expect((await json(await crm.request.get(crmPath))).deliveries).not.toContainEqual(
      expect.objectContaining({ subject: "Captación: Exclusividad aceptada" }),
    );

    await customer.unroute(detailUrl);
    await conflict.getByRole("button", { name: "Entendido" }).click();
    await expect(customer.getByText(/127,500/)).toBeVisible();
    await expect(consent).not.toBeChecked();
    await expect(accept).toBeDisabled();
    await consent.check();
    const acceptedResponse = customer.waitForResponse(r => r.url().endsWith(capturePath) && r.request().method() === "POST");
    await accept.click();
    expect((await acceptedResponse).ok()).toBeTruthy();
    await expect(ready).toBeVisible({ timeout: 3_000 });
    await ready.click();
    await expect(publish).toBeEnabled();
    await expect(staff.getByRole("button", { name: "Inventario: 1 pendientes" })).toBeVisible();
    const advisorPage = await advisor.newPage();
    await advisorPage.goto(`/crm?capture=${capture.id}`);
    await expect(advisorPage.getByRole("heading", { name: captureTitle, exact: true })).toBeVisible();
    await expect(advisorPage.getByLabel("Asesor responsable")).toBeHidden();
    await expect.poll(async () => {
      const { deliveries } = await json(await crm.request.get(crmPath));
      return deliveries.filter((row: Delivery) => row.audience === "team" && row.channel === "telegram"
        && row.subject === "Captación: Exclusividad aceptada").map((row: Delivery) => row.status);
    }).toEqual(["blocked"]);
    await publish.click();
    await expect(customer.getByText(/Tu propiedad ya está publicada/i).first()).toBeVisible();
    await expect(staff.getByRole("button", { name: "Inventario: 1 pendientes" })).toBeHidden();

    const published = await json(await owner.request.get(capturePath));
    expect(published.status).toBe("published");
    const publicResponse = await other.request.get(`/api/properties/${published.property_id}`);
    expect((await json(publicResponse)).title).toBe(captureTitle);
    expect(await publicResponse.text()).not.toContain("Domicilio privado E2E");
    const publicCatalog = await json(await other.request.get(catalogPath));
    expect(publicCatalog.results).toContainEqual(expect.objectContaining({ title: captureTitle }));

    await session(other, "calendar@maia-e2e.invalid", true);
    expect((await other.request.get(crmPath)).status()).toBe(403);
    await expect.poll(async () => {
      const { deliveries } = await json(await crm.request.get(crmPath));
      return deliveries.filter((row: Delivery) =>
        row.audience === "owner" && row.subject === "Tu propiedad ya está publicada")
        .map(({ channel, status }: Delivery) => `${channel}:${status}`).sort();
    }, { timeout: 10_000 }).toEqual(["email:stored", "whatsapp:simulated"]);
    expect(fullPageLoads).toBe(0);
  } finally {
    await Promise.all([owner.close(), crm.close(), other.close(), advisor.close()]);
  }
});
