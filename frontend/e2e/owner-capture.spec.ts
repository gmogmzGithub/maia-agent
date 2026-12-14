import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type BrowserContext } from "@playwright/test";

const password = "only-for-maia-e2e";
const ownerEmail = "owner@maia-e2e.invalid";
const otherEmail = "other@maia-e2e.invalid";
const adminEmail = "admin@maia-e2e.invalid";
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

test("propietario y CRM avanzan de captación a publicación sin recargar", async ({ browser, baseURL }) => {
  const owner = await browser.newContext({ baseURL });
  const crm = await browser.newContext({ baseURL });
  const other = await browser.newContext({ baseURL });
  try {
    for (const context of [owner, crm, other]) {
      await context.route("**/*", route => {
        const origin = new URL(route.request().url()).origin;
        return origin === baseURL ? route.continue() : route.abort();
      });
    }
    const ownerHeaders = await session(owner, ownerEmail);
    await session(crm, adminEmail, true);
    await session(other, otherEmail);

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
          private_address: "Domicilio privado E2E 123", title: captureTitle, price: "123000",
          latitude: 20.67, longitude: -103.35, phone_confirmed: true,
        },
      },
    }));
    const capturePath = `/api/capture/requests/${capture.id}`;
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
    await expect(customer.getByRole("button", { name: /^Revisar acuerdo/ }).first()).toBeVisible();
    await customer.getByRole("button", { name: /^Revisar acuerdo/ }).first().click();
    await expect(customer.getByRole("button", { name: "Aceptar exclusividad", exact: true })).toBeDisabled();

    const approved = await json(await owner.request.get(capturePath));
    expect(approved.agreement).toBeNull();
    expect((await other.request.get(`${capturePath}/contract`)).status()).toBe(404);
    expect((await other.request.get(`/api/properties/${approved.property_id}`)).status()).toBe(404);
    const publish = staff.getByRole("button", { name: "Publicar inmueble", exact: true }).first();
    await expect(publish).toBeHidden();

    await customer.getByLabel(/He leído y acepto el contrato/).check();
    const acceptedResponse = customer.waitForResponse(r => r.url().endsWith(capturePath) && r.request().method() === "POST");
    await customer.getByRole("button", { name: "Aceptar exclusividad", exact: true }).click();
    expect((await acceptedResponse).ok()).toBeTruthy();
    await expect(publish).toBeEnabled({ timeout: 3_000 });
    await expect(staff.getByRole("button", { name: "Inventario: 1 pendientes" })).toBeVisible();
    await publish.click();
    await expect(customer.getByText(/Tu propiedad ya está publicada/i).first()).toBeVisible();
    await expect(staff.getByRole("button", { name: "Inventario: 1 pendientes" })).toBeHidden();

    const published = await json(await owner.request.get(capturePath));
    expect(published.status).toBe("published");
    const publicResponse = await other.request.get(`/api/properties/${published.property_id}`);
    expect((await json(publicResponse)).title).toBe(captureTitle);
    expect(await publicResponse.text()).not.toContain("Domicilio privado E2E");

    const crmPath = `/api/crm/captures/${capture.id}`;
    await expect.poll(async () => {
      const { deliveries } = await json(await crm.request.get(crmPath));
      return deliveries.filter((row: { subject: string; audience: string }) =>
        row.audience === "owner" && row.subject === "Tu propiedad ya está publicada")
        .map(({ channel, status }: { channel: string; status: string }) => `${channel}:${status}`).sort();
    }, { timeout: 10_000 }).toEqual(["email:stored", "whatsapp:simulated"]);
    expect(fullPageLoads).toBe(0);
  } finally {
    await Promise.all([owner.close(), crm.close(), other.close()]);
  }
});
