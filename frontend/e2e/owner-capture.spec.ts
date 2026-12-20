import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type BrowserContext } from "@playwright/test";
import { compose, django, sql, withDatabaseLock } from "./lab";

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

async function draftWithPhotos(owner: BrowserContext, headers: Record<string, string>, title: string) {
  let capture = await json(await owner.request.post("/api/capture/requests", {
    headers,
    data: {
      id: randomUUID(),
      revision: 0,
      data: {
        name: "Propietario E2E", municipality: "Zapopan", neighborhood: "Centro",
        private_address: "Domicilio privado E2E 123", title,
        operation: "sale", price: "123000",
        latitude: 20.67, longitude: -103.35, phone_confirmed: true,
      },
    },
  }));
  for (let index = 0; index < 5; index++) {
    capture = await json(await owner.request.post(`/api/capture/requests/${capture.id}/upload`, {
      headers,
      multipart: {
        kind: "photo", request_id: randomUUID(), revision: String(capture.revision),
        file: { name: `foto-${index}.png`, mimeType: "image/png", buffer: image },
      },
    }));
  }
  return capture;
}

test("el CRM aplica una sugerencia de descripción solo cuando el asesor la elige", async ({ page, baseURL }) => {
  await page.route("**/*", route => new URL(route.request().url()).origin === baseURL
    ? route.continue() : route.abort());
  await session(page.context(), adminEmail, true);
  await page.goto("/crm?section=inventory");
  await page.getByRole("button", { name: /Nueva propiedad/ }).click();
  const description = page.getByRole("textbox", { name: "Descripción pública" });
  const suggest = page.getByRole("button", { name: "Sugerir con Maia" });
  const preview = page.getByRole("region", { name: "Sugerencia de Maia" });
  await description.fill("Patio privado");
  await suggest.click();
  await expect(preview).toContainText("Un espacio para disfrutar: Patio privado.");
  await expect(description).toHaveValue("Patio privado");

  await description.fill("Jardín privado");
  await preview.getByRole("button", { name: "Usar este texto" }).click();
  await expect(description).toHaveValue("Jardín privado");
  await expect(page.getByRole("alert").filter({ hasText: "La ficha cambió" })).toBeVisible();

  await suggest.click();
  await expect(preview).toContainText("Un espacio para disfrutar: Jardín privado.");
  await preview.getByRole("button", { name: "Usar este texto" }).click();
  await expect(description).toHaveValue("Un espacio para disfrutar: Jardín privado.");
  await expect(preview).toBeHidden();
});

test("F1 conserva la revisión cuando la preparación del segundo aviso falla", async ({ browser, baseURL }) => {
  const owner = await browser.newContext({ baseURL });
  const crm = await browser.newContext({ baseURL });
  try {
    for (const context of [owner, crm]) {
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const ownerHeaders = await session(owner, ownerEmail);
    await session(crm, adminEmail, true);
    const title = "Casa F1 fallo al preparar aviso";
    const row = await draftWithPhotos(owner, ownerHeaders, title);
    const path = `/api/crm/captures/${row.id}`;
    await json(await owner.request.post(`/api/capture/requests/${row.id}`, {
      headers: ownerHeaders, data: { action: "submit", revision: row.revision },
    }));
    const before = await json(await crm.request.get(path));
    const page = await crm.newPage();
    await page.goto("/crm?section=captures");
    await page.getByText(title, { exact: true }).click();
    const responsible = page.locator('select[name="advisor"]');
    const notes = page.getByLabel("Notas privadas", { exact: true });
    const representation = page.getByLabel("Verifiqué al propietario o representante y el inmueble");
    const approve = page.getByRole("button", { name: "Solo aprobar", exact: true });
    const selected = (await responsible.locator("option").last().getAttribute("value"))!;
    await responsible.selectOption(selected);
    await notes.fill("Nota local que debe conservarse al fallar el aviso.");
    await representation.check();

    sql(`CREATE FUNCTION f1_fail_second_approval_notice() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF NEW.capture_id = '${row.id}'::uuid AND NEW.channel = 'whatsapp'
           AND NEW.attachment->>'notice' = 'approval' THEN
          RAISE EXCEPTION 'Fallo temporal sintético al preparar el segundo aviso' USING ERRCODE = '08006';
        END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER f1_fail_second_approval_notice BEFORE INSERT ON core_capturedelivery
      FOR EACH ROW EXECUTE FUNCTION f1_fail_second_approval_notice();`);
    const approvalResponse = () => page.waitForResponse(response =>
      new URL(response.url()).pathname === path && response.request().method() === "POST");
    try {
      const failed = approvalResponse();
      await approve.click();
      expect((await failed).status()).toBe(503);
      await expect(page.getByRole("dialog").getByText("No pudimos completar la solicitud. Intenta de nuevo.", { exact: true })).toBeVisible();
      const unchanged = await json(await crm.request.get(path));
      expect(unchanged).toMatchObject({ status: "submitted", revision: before.revision, property_id: null,
        events: before.events });
      expect(unchanged.deliveries.map((notice: { id: number }) => notice.id).sort())
        .toEqual(before.deliveries.map((notice: { id: number }) => notice.id).sort());
      await page.getByRole("button", { name: "Entendido", exact: true }).click();
      await expect(notes).toHaveValue("Nota local que debe conservarse al fallar el aviso.");
      await expect(responsible).toHaveValue(selected);
      await expect(representation).toBeChecked();
    } finally {
      sql(`DROP TRIGGER f1_fail_second_approval_notice ON core_capturedelivery;
           DROP FUNCTION f1_fail_second_approval_notice();`);
    }

    const retry = approvalResponse();
    await approve.click();
    expect((await retry).status()).toBe(200);
    const approved = await json(await crm.request.get(path));
    expect(approved).toMatchObject({ status: "approved", revision: before.revision + 1,
      review_notes: "Nota local que debe conservarse al fallar el aviso.", advisor_id: Number(selected) });
    expect(approved.events.filter((event: { action: string }) => event.action === "approve")).toHaveLength(1);
    const oldIds = new Set(before.deliveries.map((notice: Delivery & { id: number }) => notice.id));
    expect(approved.deliveries.filter((notice: Delivery & { id: number }) => !oldIds.has(notice.id))
      .map((notice: Delivery) => notice.channel).sort()).toEqual(["email", "telegram", "whatsapp"]);
    await page.getByText("Historial y avisos", { exact: true }).click();
    const notice = page.getByText("Captación: Captación aprobada", { exact: true }).locator("..");
    await expect(notice).toContainText("Falta destinatario o proveedor", { timeout: 12_000 });
    const telegram = approved.deliveries.find((item: Delivery) => item.subject === "Captación: Captación aprobada");
    const retryNotice = approvalResponse();
    await notice.getByRole("button", { name: "Reintentar aviso", exact: true }).click();
    const retriedNotice = await retryNotice;
    expect(retriedNotice.ok(), await retriedNotice.text()).toBe(true);
    expect(retriedNotice.request().postDataJSON()).toMatchObject({ action: "retry_delivery", delivery_id: telegram.id });
    await expect(notice).toContainText("Falta destinatario o proveedor", { timeout: 12_000 });
    await expect(notice).toHaveCount(1);
  } finally {
    await Promise.all([owner.close(), crm.close()]);
  }
});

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
    const capture = await draftWithPhotos(owner, ownerHeaders, captureTitle);
    const capturePath = `/api/capture/requests/${capture.id}`;
    const crmPath = `/api/crm/captures/${capture.id}`;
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
    const back = staff.getByRole("button", { name: /Volver a solicitudes/ });
    if (await back.isVisible()) await back.click();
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
    if (await back.isVisible()) await back.click();
    await expect(staff.getByRole("tabpanel", { name: /^Por atender/ })).toBeVisible();
    await expect(ready).toHaveCount(0);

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
    await staff.getByRole("button", { name: "Inventario", exact: true }).click();
    const inventory = staff.getByRole("region", { name: "Inventario de propiedades" });
    await inventory.getByRole("searchbox", { name: "Buscar propiedad" }).fill(captureTitle);
    const row = inventory.getByRole("row").filter({ hasText: captureTitle });
    await expect(row).toHaveCount(1);
    await expect(row.getByText("Publicada", { exact: true })).toBeVisible();
    expect(fullPageLoads).toBe(0);

    sql("UPDATE core_user SET is_staff = false WHERE email = 'advisor@maia-e2e.invalid'");
    try {
      await advisorPage.evaluate(() => window.dispatchEvent(new Event("focus")));
      expect((await advisor.request.get(crmPath)).status()).toBe(403);
      await expect(advisorPage.getByRole("heading", { name: "Bienvenido de vuelta." })).toBeVisible();
      await expect(advisorPage.getByRole("heading", { name: captureTitle, exact: true })).toBeHidden();
    } finally {
      sql("UPDATE core_user SET is_staff = true WHERE email = 'advisor@maia-e2e.invalid'");
    }
  } finally {
    await Promise.all([owner.close(), crm.close(), other.close(), advisor.close()]);
  }
});

for (const manualFirst of [true, false]) {
  test(`C1 publica una vez cuando ${manualFirst ? "CRM" : "el trabajo de la cola"} entra primero`, async ({
    browser, baseURL, request,
  }) => {
    const owner = await browser.newContext({ baseURL });
    const crm = await browser.newContext({ baseURL });
    owner.setDefaultTimeout(10_000);
    crm.setDefaultTimeout(10_000);
    let paused = false;
    function resumeWorker() {
      if (paused) {
        compose("unpause", "worker");
        paused = false;
      }
    }
    try {
      const ownerHeaders = await session(owner, ownerEmail);
      const crmHeaders = await session(crm, adminEmail, true);
      const title = `Casa C1 ${manualFirst ? "CRM primero" : "worker primero"}`;
      const capture = await draftWithPhotos(owner, ownerHeaders, title);
      const id = String(capture.id);
      expect(id).toMatch(/^[0-9a-f-]{36}$/);
      const ownerPath = `/api/capture/requests/${id}`;
      const crmPath = `/api/crm/captures/${id}`;
      const submitted = await json(await owner.request.post(ownerPath, {
        headers: ownerHeaders, data: { action: "submit", revision: capture.revision },
      }));
      await json(await crm.request.post(crmPath, {
        headers: crmHeaders,
        data: {
          action: "approve", revision: submitted.revision,
          representation_verified: true, authorize_publication: true,
        },
      }));

      const staff = await crm.newPage();
      await staff.goto(`/crm?capture=${id}`);
      await expect(staff.getByRole("heading", { name: title, exact: true })).toBeVisible();
      await staff.getByRole("tab", { name: /^Todas\b/ }).click();
      const record = async () => json(await crm.request.get(crmPath));
      const before = await record();
      expect(before.publication_authorization.state).toBe("waiting");
      expect((await request.get(`/api/properties/${before.property_id}`)).status()).toBe(404);

      const customer = await owner.newPage();
      await customer.goto("/propietarios");
      await customer.getByRole("button", { name: new RegExp(`${title}.*Revisar acuerdo`) }).click();
      await customer.getByLabel(/He leído y acepto el contrato/).check();
      let loads = 0;
      staff.on("load", () => loads++);
      customer.on("load", () => loads++);
      compose("pause", "worker");
      paused = true;
      const acceptance = customer.waitForResponse(response => response.url().endsWith(ownerPath)
        && response.request().method() === "POST");
      await customer.getByRole("button", { name: "Aceptar exclusividad", exact: true }).click();
      expect((await acceptance).status()).toBe(200);
      const queued = await record();
      expect(queued).toMatchObject({ status: "accepted", publication_authorization: { state: "queued" } });

      const jobs = () => sql("SELECT status FROM procrastinate_jobs WHERE task_name='publish_authorized_capture' "
        + `AND args->>'capture_id'='${id}' ORDER BY id`).split("\n");
      expect(jobs()).toEqual(["todo"]);
      const publishManual = () => crm.request.post(crmPath, {
        headers: crmHeaders, data: { action: "publish", revision: queued.revision },
      });
      const waiters = () => Number(sql(
        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' "
        + "AND query LIKE 'SELECT%core_capture%'",
      ));
      let manual: Promise<APIResponse> | undefined;
      await withDatabaseLock(`SELECT id FROM core_capture WHERE id='${id}' FOR UPDATE`, async () => {
        if (manualFirst) manual = publishManual();
        else resumeWorker();
        await expect.poll(waiters, { timeout: 12_000 }).toBe(1);
        if (manualFirst) resumeWorker();
        else manual = publishManual();
        await expect.poll(waiters, { timeout: 12_000 }).toBe(2);
        expect(jobs()).toEqual(["doing"]);
      });
      expect(manual).toBeDefined();
      expect((await json(await manual!)).publication_authorization.state).toBe("published");
      await expect.poll(jobs).toEqual(["succeeded"]);

      const effects = async () => {
        const result = await record();
        return {
          transition: result.events.filter((event: { action: string }) => event.action === "publication_published"),
          automatic: result.events.filter((event: { action: string }) => event.action === "automatic_publication"),
          notices: result.deliveries.filter((delivery: Delivery) => [
            "Captación: Propiedad publicada", "Tu propiedad ya está publicada",
          ].includes(delivery.subject)),
        };
      };
      await expect(customer.getByText(/Tu propiedad ya está publicada/i).first()).toBeVisible();
      await expect(staff.getByRole("button", { name: new RegExp(`${title}.*Publicada`) })).toBeVisible();
      expect(loads).toBe(0);
      expect(await json(await owner.request.get(ownerPath))).toMatchObject({
        status: "published", publication_authorization: { state: "published" },
      });
      const publicPage = await request.get(`/propiedades/${before.property_id}`);
      expect(publicPage.status()).toBe(200);
      expect(await publicPage.text()).toContain(title);
      expect(await publicPage.text()).not.toContain("Domicilio privado E2E");
      const publicProperty = await json(await request.get(`/api/properties/${before.property_id}`));
      expect(publicProperty.photos).toHaveLength(5);
      const photo = publicProperty.photos[0];
      const publicPhoto = await request.get(photo);
      expect(publicPhoto.status()).toBe(200);
      expect(publicPhoto.headers()["cache-control"]).toContain("no-store");
      await expect.poll(async () => (await effects()).notices.map((notice: Delivery) =>
        `${notice.channel}:${notice.status}`).sort(), { timeout: 15_000 })
        .toEqual(["email:stored", "telegram:blocked", "whatsapp:simulated"]);
      const published = await effects();
      expect(published.transition).toHaveLength(1);
      expect(published.automatic).toHaveLength(manualFirst ? 0 : 1);
      django(`from worker.tasks import publish_authorized_capture; publish_authorized_capture.defer(capture_id='${id}')`);
      await expect.poll(jobs, { timeout: 15_000 }).toEqual(["succeeded", "succeeded"]);
      expect(await effects()).toEqual(published);

      const active = await record();
      await json(await crm.request.post(crmPath, {
        headers: crmHeaders, data: { action: "withdraw", revision: active.revision, summary: "Retirada sintética C1" },
      }));
      expect((await request.get(photo)).status()).toBe(404);
      expect((await owner.request.get(photo)).status()).toBe(200);
    } finally {
      resumeWorker();
      await Promise.all([owner.close(), crm.close()]);
    }
  });
}

test("C5 conserva la corrección al volver y actualiza los pendientes hasta vencer la sesión", async ({ browser, baseURL }) => {
  test.setTimeout(60_000);
  const owner = await browser.newContext({ baseURL });
  const crm = await browser.newContext({ baseURL });
  try {
    for (const context of [owner, crm]) {
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const ownerHeaders = await session(owner, ownerEmail);
    const crmHeaders = await session(crm, adminEmail, true);
    async function submit(title: string) {
      const row = await draftWithPhotos(owner, ownerHeaders, title);
      return await json(await owner.request.post(`/api/capture/requests/${row.id}`, {
        headers: ownerHeaders, data: { action: "submit", revision: row.revision },
      }));
    }
    const first = await submit("C5 primer pendiente");
    const page = await crm.newPage();
    await page.goto("/crm?section=captures");
    const filter = page.getByRole("tab", { name: /^Por atender/ });
    await filter.click();
    const pendingCount = async () => (await json(await crm.request.get("/api/crm/attention"))).captures.length;
    const initialCount = await pendingCount();
    const badge = (count: number) => page.getByRole("button", { name: `Solicitudes de captación: ${count} pendientes` });
    await expect(badge(initialCount)).toBeVisible();
    await page.getByText("C5 primer pendiente", { exact: true }).click();

    let releaseRead!: () => void;
    let receivedRead = false;
    const holdRead = new Promise<void>(resolve => { releaseRead = resolve; });
    await page.route("**/api/crm/captures", async route => {
      if (receivedRead) {
        await route.continue();
        return;
      }
      const oldData = await route.fetch();
      receivedRead = true;
      await holdRead;
      await route.fulfill({ response: oldData });
    });
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect.poll(() => receivedRead).toBe(true);
    await page.getByRole("button", { name: "Corregir información" }).click();
    const title = page.getByLabel("Título", { exact: true });
    await title.fill("Corrección local que sigue abierta");
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    const late = page.waitForResponse(response => response.url().endsWith("/api/crm/captures"));
    releaseRead();
    expect((await late).ok()).toBe(true);
    await crm.setOffline(true);
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(page.getByLabel("Solicitudes de captación: conteo no disponible")).toBeVisible();
    await expect(title).toHaveValue("Corrección local que sigue abierta");

    await crm.setOffline(false);
    await submit("C5 segundo pendiente");
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    expect(await pendingCount()).toBe(initialCount + 1);
    await expect(badge(initialCount + 1)).toBeVisible();
    await expect(page.getByRole("tab", { selected: true, includeHidden: true })).toContainText("Por atender");
    await expect(title).toHaveValue("Corrección local que sigue abierta");

    await json(await crm.request.post(`/api/crm/captures/${first.id}`, {
      headers: crmHeaders, data: { action: "reject", revision: first.revision },
    }));
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(badge(initialCount)).toBeVisible();
    await expect(title).toHaveValue("Corrección local que sigue abierta");
    await json(await crm.request.post("/api/auth/logout", { headers: crmHeaders, data: {} }));
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page.getByRole("heading", { name: "Bienvenido de vuelta." })).toBeVisible();
    await expect(title).toBeHidden();
    expect((await crm.request.get(`/api/crm/captures/${first.id}`)).status()).toBe(403);
  } finally {
    await Promise.all([owner.close(), crm.close()]);
  }
});

test("F1 conserva el contexto de teclado al limpiar un filtro vacío del inventario", async ({ browser, baseURL }) => {
  const crm = await browser.newContext({ baseURL });
  try {
    await crm.route("**/*", route => new URL(route.request().url()).origin === baseURL
      ? route.continue() : route.abort());
    await session(crm, adminEmail, true);
    const page = await crm.newPage();
    await page.goto("/crm?section=inventory");
    const inventory = page.getByRole("region", { name: "Inventario de propiedades" });
    const search = inventory.getByRole("searchbox", { name: "Buscar propiedad" });
    const knownRow = inventory.getByRole("row").filter({ hasText: "Casa E2E con agenda" });
    await expect(knownRow).toBeVisible();

    await search.fill("Propiedad sin coincidencias F1");
    await expect(inventory.getByRole("heading", { name: "No hay coincidencias." })).toBeVisible();
    await expect(inventory.getByRole("status")).toHaveText(/^0 de [1-9]\d* propiedades$/);
    await expect(knownRow).toBeHidden();
    const agenda = page.getByRole("button", { name: "Citas", exact: true });
    await agenda.focus();
    await agenda.press("Enter");
    await expect(page.getByRole("heading", { name: "Agenda del equipo" })).toBeVisible();
    const inventoryTab = page.getByRole("button", { name: "Inventario", exact: true });
    await inventoryTab.focus();
    await inventoryTab.press("Enter");
    await expect(search).toHaveValue("Propiedad sin coincidencias F1");
    await expect(inventory.getByRole("heading", { name: "No hay coincidencias." })).toBeVisible();
    const clear = inventory.getByRole("button", { name: "Limpiar filtros", exact: true });
    await clear.focus();
    await clear.press("Enter");
    await expect(knownRow).toBeVisible();
    await expect(search).toBeFocused();
    await expect(search).toHaveValue("");
  } finally {
    await crm.close();
  }
});
