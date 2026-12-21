import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type Locator, type Page, type Response } from "@playwright/test";
import { compose, sql, withDatabaseLock } from "./lab";

async function read(response: APIResponse | Response) {
  expect(response.ok(), `HTTP ${response.status()} ${response.url()} ${await response.text()}`).toBeTruthy();
  return response.json();
}

type CalendarAudit = {
  creates: { id: string; summary: string }[];
  events: { id: string; summary: string; start: { dateTime: string }; end: { dateTime: string } }[];
  lookups: string[];
  changes: { id: string; method: string }[];
};

function calendarAudit(): CalendarAudit {
  return JSON.parse(compose("exec", "-T", "model", "python", "-c",
    "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8080/audit/calendar', timeout=5).read().decode())",
  ));
}

function calendarControl(data: Record<string, unknown>) {
  const payload = Buffer.from(JSON.stringify(data)).toString("base64");
  compose("exec", "-T", "model", "python", "-c",
    "import base64, sys; from urllib.request import Request, urlopen; "
    + "urlopen(Request('http://127.0.0.1:8080/audit/calendar', data=base64.b64decode(sys.argv[1])), timeout=5).read()",
    payload,
  );
}

async function verifyContact(page: Page, person: string, phone: string) {
  const contact = page.locator("form.contact-card");
  const activate = (control: Locator) => process.env.MAIA_E2E_DEVICE ? control.tap() : control.click();
  await contact.getByRole("textbox", { name: "Celular", exact: true }).fill(phone);
  await contact.getByLabel(/Nombre/).fill(person);
  await expect(contact.getByRole("checkbox", { name: /recibir seguimiento/ })).not.toBeChecked();
  if (process.env.MAIA_E2E_DEVICE) {
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
  }
  await activate(contact.getByRole("button", { name: "Revisar número" }));
  await activate(contact.getByRole("button", { name: "Generar código de prueba" }));
  const code = contact.getByLabel("Código de prueba");
  await expect(code).toHaveText(/^\d{6}$/);
  await contact.getByLabel("Código de seis dígitos").fill(await code.innerText());
  await activate(contact.getByRole("button", { name: "Verificar celular", exact: true }));
  await activate(page.getByText("Mi contacto y preferencias de WhatsApp", { exact: true }));
  await expect(page.getByText(/Contacto registrado en modo de prueba/)).toBeVisible();
}

test("el campo Celular queda visible al reducirse el área visible del iPhone", async ({ browser }) => {
  test.skip(process.env.MAIA_E2E_DEVICE !== "iphone", "Requiere el perfil de iPhone");
  const context = await browser.newContext({
    viewport: { width: 430, height: 932 },
    isMobile: true,
    hasTouch: true,
    baseURL: "http://127.0.0.1:13000",
  });
  try {
    const page = await context.newPage();
    await page.goto("/#inventario");
    await page.getByRole("link", { name: "Casa de prueba para visita", exact: true }).click();
    await page.getByRole("link", { name: /Me interesa esta propiedad/ }).tap();
    const phone = page.locator(".contact-card").getByRole("textbox", { name: "Celular", exact: true });
    await phone.tap();
    // The emulated profile has no native keyboard. Reproduce the reduced visual viewport.
    await page.evaluate(() => {
      const viewport = window.visualViewport!;
      Object.defineProperty(viewport, "height", { configurable: true, value: 295 });
      viewport.dispatchEvent(new Event("resize"));
    });
    await expect(phone).toBeFocused();
    await expect(phone).toHaveCSS("font-size", "16px");
    await expect.poll(() => phone.evaluate((field) => {
      const input = field.getBoundingClientRect();
      const pane = field.closest(".chat-messages")!.getBoundingClientRect();
      return input.top >= pane.top && input.bottom <= pane.bottom;
    })).toBe(true);
  } finally {
    await context.close();
  }
});

const scenarios = [
  {
    name: "el asesor conserva la solicitud de visita cuando Calendar no está conectado",
    title: "Casa de prueba para visita", person: "Prospecto de prueba", phone: "+523312345680",
    account: "advisor", municipality: "Tonalá", connected: false, lostResponse: false,
  },
  {
    name: "la confirmación del prospecto crea una sola cita",
    title: "Casa E2E con agenda", person: "Prospecto con agenda", phone: "+523312345681",
    account: "calendar", municipality: "Zapopan", connected: true, lostResponse: false,
  },
  {
    name: "la cola recupera la cita sin duplicarla cuando Calendar pierde la respuesta",
    title: "Casa E2E con respuesta perdida", person: "Prospecto para recuperación", phone: "+523312345682",
    account: "calendar-recovery", municipality: "Zapopan", connected: true, lostResponse: true,
  },
];

for (const { name, title, person, phone, account, municipality, connected, lostResponse } of scenarios) {
  test(name, async ({ browser, baseURL }) => {
    if (lostResponse) test.setTimeout(180_000);
    const prospect = await browser.newContext({ baseURL });
    const advisor = await browser.newContext({ baseURL });
    const other = await browser.newContext({ baseURL });
    try {
      for (const context of [prospect, advisor, other]) {
        await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
          ? route.continue() : route.abort());
      }
      const session = await read(await advisor.request.get("/api/session"));
      const login = await read(await advisor.request.post("/api/auth/login", {
        headers: { "X-CSRFToken": session.csrf_token },
        data: { email: `${account}@maia-e2e.invalid`, password: "only-for-maia-e2e" },
      }));
      const headers = { "X-CSRFToken": login.csrf_token };
      const crm = await advisor.newPage();
      crm.setDefaultTimeout(10_000);
      await crm.goto("/crm");
      await crm.getByRole("button", { name: "Prospectos", exact: true }).click();

      const website = await prospect.newPage();
      website.setDefaultTimeout(10_000);
      await website.goto("/#inventario");
      await website.getByRole("combobox", { name: "Ubicación" }).fill(municipality);
      await website.getByRole("option", { name: `${municipality} Estado sin indicar`, exact: true }).click();
      await website.getByRole("button", { name: /^Buscar/ }).click();
      await website.getByRole("link", { name: title, exact: true }).click();
      await expect(website).toHaveURL(/\/propiedades\/\d+$/);
      const propertyId = Number(new URL(website.url()).pathname.split("/").at(-1));
      expect(propertyId).toBeGreaterThan(0);
      const interest = website.waitForResponse(response =>
        /\/api\/conversations\/[^/]+\/messages$/.test(response.url()) &&
        response.request().method() === "POST"
      );
      await website.getByRole("link", { name: /Me interesa esta propiedad/ }).click();
      const conversation = await read(await interest);
      const channel = `/api/conversations/${conversation.id}`;
      expect(conversation.has_interest).toBe(true);
      expect(conversation.contact_registered).toBe(false);
      expect(conversation.appointments).toEqual([]);
      expect(await read(await advisor.request.get("/api/crm/prospects"))).toEqual([]);

      await verifyContact(website, person, phone);

      const registered = await read(await prospect.request.get(channel));
      expect(registered.followup_permission).toBe(false);
      expect(registered.contact_verification_simulated).toBe(true);
      await other.request.get("/api/session");
      expect((await other.request.get(channel)).status()).toBe(404);
      await crm.getByRole("button", { name: new RegExp(person) }).click();
      await expect(crm.getByRole("heading", { name: person })).toBeVisible();

      if (connected) {
        await crm.getByRole("button", { name: "Citas", exact: true }).click();
        await expect(crm.getByText("0 visitas registradas")).toBeVisible();
        const composer = website.getByRole("textbox", { name: "Describe la propiedad que buscas" });
        await composer.fill(`Consultar horarios para el inmueble ${propertyId}.`);
        await website.getByRole("button", { name: "Enviar mensaje" }).click();
        await expect(website.getByText("Hay un horario disponible.", { exact: true })).toBeVisible({ timeout: 15_000 });
        const offered = await read(await prospect.request.get(channel));
        expect(offered.visit_proposal).toBeNull();
        expect(offered.appointments).toEqual([]);

        await composer.fill(`Me funciona el primer horario del inmueble ${propertyId}.`);
        await website.getByRole("button", { name: "Enviar mensaje" }).click();
        const button = website.getByRole("button", { name: "Confirmar visita", exact: true });
        await expect(button).toBeVisible({ timeout: 15_000 });
        const proposal = await read(await prospect.request.get(channel));
        expect(proposal.appointments).toEqual([]);
        expect(proposal.visit_proposal.property_id).toBe(propertyId);

        const path = `${channel}/visits/confirm`;
        const confirmation = { proposal_id: proposal.visit_proposal.id, confirmed: true };
        const csrf = async (context: typeof prospect) =>
          ({ "X-CSRFToken": (await read(await context.request.get("/api/session"))).csrf_token });
        expect((await other.request.post(path, {
          headers: await csrf(other), data: confirmation,
        })).status()).toBe(404);
        const ownerHeaders = await csrf(prospect);
        expect((await prospect.request.post(path, {
          headers: ownerHeaders, data: { ...confirmation, confirmed: false },
        })).status()).toBe(409);
        expect((await read(await prospect.request.get(channel))).appointments).toEqual([]);

        const summary = `Maia · ${title}`;
        const writes = (audit: CalendarAudit) => audit.creates.filter(create => create.summary === summary);
        expect(writes(calendarAudit())).toEqual([]);

        const first = website.waitForResponse(response =>
          response.url().endsWith(path) && response.request().method() === "POST");
        await button.click();
        const { appointment } = await read(await first);
        const replay = await read(await prospect.request.post(path, {
          headers: ownerHeaders, data: confirmation,
        }));
        expect(replay.appointment.id).toBe(appointment.id);
        if (lostResponse) {
          await expect.poll(async () => {
            const current = await read(await prospect.request.get(channel));
            return current.appointments.find((visit: { id: string }) => visit.id === appointment.id);
          }, { timeout: 12_000 }).toMatchObject({ status: "pending", operation_status: "verifying" });
          await expect(website.getByText(/Estamos verificando la operación con Google/)).toBeVisible();
          expect(writes(calendarAudit())).toHaveLength(1);
        }
        await expect(website.getByText(/^Confirmada ·/)).toBeVisible({
          // Recovery runs every minute and waits at least one minute after the lost response.
          timeout: lostResponse ? 135_000 : 12_000,
        });
        await expect(crm.getByText("1 visitas registradas")).toBeVisible({ timeout: 3_000 });
        const visits = await read(await advisor.request.get("/api/crm/appointments"));
        expect(visits).toHaveLength(1);
        expect(visits[0]).toMatchObject({ id: appointment.id, status: "confirmed", operation_status: "completed" });
        const audit = calendarAudit();
        expect(writes(audit)).toEqual([{ id: visits[0].observed.id, summary }]);
        const events = audit.events.filter(event => event.summary === summary);
        expect(events).toHaveLength(1);
        if (lostResponse) expect(audit.lookups).toContain(visits[0].observed.id);
        expect(events[0]).toMatchObject({
          id: visits[0].observed.id,
          extendedProperties: { private: { maia_appointment: appointment.id } },
        });
        expect(Date.parse(events[0].start.dateTime)).toBe(Date.parse(proposal.visit_proposal.start));
        expect(Date.parse(events[0].end.dateTime)).toBe(Date.parse(proposal.visit_proposal.end));
        if (!lostResponse) {
          const menu = website.getByRole("button", { name: "Menú", exact: true });
          if (await menu.isVisible()) await menu.click();
          await website.getByRole("link", { name: "Propiedades", exact: true }).click();
          const back = website.getByRole("button", { name: /Volver a la conversación/ });
          await expect(back).toBeVisible();
          await expect(website.getByText(/^Confirmada ·/)).toBeHidden();
          await website.goBack();
          await expect(website.getByText(/^Confirmada ·/)).toBeVisible();
          await website.goForward();
          await expect(back).toBeVisible();
          await back.click();
          await expect(website.getByText(/^Confirmada ·/)).toBeVisible();
          await website.getByRole("link", { name: "Maia, inicio" }).click();
          await expect(website.getByRole("heading", { name: "¿Dónde te gustaría vivir?" })).toBeVisible();
          await expect(website.getByText(/^Confirmada ·/)).toBeHidden();
          await website.getByRole("button", { name: "Continuar conversación" }).click();
          await expect(website.getByText(/^Confirmada ·/)).toBeVisible();
          expect((await read(await prospect.request.get(channel))).appointments).toMatchObject([
            { id: appointment.id, status: "confirmed" },
          ]);
        }
        return;
      }

      const booking = {
        conversation_id: conversation.id, property_id: propertyId, request_id: randomUUID(),
        start: new Date(Date.now() + 48 * 3600_000).toISOString(),
      };
      const sendBooking = (confirmed: boolean) => advisor.request.post("/api/crm/appointments", {
        headers, data: { ...booking, confirmed },
      });
      expect((await sendBooking(false)).status()).toBe(422);
      expect((await read(await prospect.request.get(channel))).human_requested).toBe(false);
      expect((await sendBooking(true)).status()).toBe(409);
      expect((await sendBooking(true)).status()).toBe(409);
      expect(await read(await advisor.request.get("/api/crm/appointments"))).toEqual([]);
      await expect(crm.getByText(/Falta asesor o conexión de Google/)).toHaveCount(1);
      const pending = await read(await prospect.request.get(channel));
      expect(pending.human_requested).toBe(true);
      expect(pending.appointments).toEqual([]);
      expect(pending.followup_permission).toBe(false);
      const replies = (value: { messages: { role: string; id: number }[] }) =>
        value.messages.filter(message => message.role === "assistant").map(message => message.id);

      const pause = crm.getByRole("checkbox", { name: "Pausar atención automática", exact: true });
      const save = crm.getByRole("button", { name: "Guardar avance" });
      const pausedBanner = website.getByText(/La atención automática está pausada por el equipo/);
      async function savePause() {
        const result = crm.waitForResponse(response =>
          /\/api\/crm\/prospects\/\d+$/.test(response.url()) && response.request().method() === "PUT"
        );
        await save.click();
        return read(await result);
      }
      await pause.check();
      expect((await savePause()).automation_paused).toBe(true);
      await expect(pausedBanner).toBeVisible({ timeout: 3_000 });

      const composer = website.getByRole("textbox", { name: "Describe la propiedad que buscas" });
      const send = website.getByRole("button", { name: "Enviar mensaje" });
      await composer.fill("Consulta durante la pausa");
      await send.click();
      await expect(crm.getByText("Consulta durante la pausa", { exact: true }).first()).toBeVisible();
      const paused = await read(await prospect.request.get(channel));
      expect(paused.processing).toBe(false);
      expect(replies(paused)).toEqual(replies(pending));

      await pause.uncheck();
      expect((await savePause()).automation_paused).toBe(false);
      await expect(pausedBanner).toBeHidden({ timeout: 3_000 });
      expect(replies(await read(await prospect.request.get(channel)))).toEqual(replies(pending));
      await composer.fill("Consulta posterior a la reanudación");
      await send.click();
      await expect(website.getByText("Retomamos la búsqueda.", { exact: true })).toBeVisible({ timeout: 15_000 });
    } finally {
      await Promise.all([prospect.close(), advisor.close(), other.close()]);
    }
  });
}

for (const winner of [0, 1]) {
  test(`A1 conserva una cita cuando el prospecto ${winner + 1} obtiene el bloqueo primero`, async ({
    browser, baseURL,
  }) => {
    const account = winner === 0 ? "calendar-race-a" : "calendar-race-b";
    const title = `Casa E2E competencia ${winner === 0 ? "A" : "B"}`;
    const calendarTitle = `Maia · ${title}`;
    const crmContext = await browser.newContext({ baseURL });
    const contexts = await Promise.all([0, 1].map(() => browser.newContext({ baseURL })));
    try {
      const csrf = await read(await crmContext.request.get("/api/session"));
      await read(await crmContext.request.post("/api/auth/login", {
        headers: { "X-CSRFToken": csrf.csrf_token },
        data: { email: `${account}@maia-e2e.invalid`, password: "only-for-maia-e2e" },
      }));
      const catalog = await read(await crmContext.request.get("/api/properties?municipality=Guadalajara"));
      const propertyId = catalog.results.find((p: { title: string }) => p.title === title).id;
      const crm = await crmContext.newPage();
      await crm.goto("/crm");
      await crm.getByRole("button", { name: "Citas", exact: true }).click();
      await expect(crm.getByText("0 visitas registradas")).toBeVisible();
      let crmLoads = 0;
      crm.on("load", () => crmLoads++);

      const contenders = await Promise.all(contexts.map(async (context, index) => {
        const page = await context.newPage();
        await page.goto(`/propiedades/${propertyId}`);
        const interest = page.waitForResponse(response =>
          /\/api\/conversations\/[^/]+\/messages$/.test(response.url())
          && response.request().method() === "POST");
        await page.getByRole("link", { name: /Me interesa esta propiedad/ }).click();
        const conversation = await read(await interest);
        const path = `/api/conversations/${conversation.id}`;
        await verifyContact(page, `Prospecto A1 ${winner + 1}.${index + 1}`, `+52331234569${winner * 2 + index}`);
        const button = page.getByRole("button", { name: "Confirmar visita", exact: true });
        async function chooseFirstSlot(previous?: string) {
          const proposal = page.waitForResponse(response =>
            response.url().endsWith(`${path}/messages`) && response.request().method() === "POST");
          await page.getByRole("textbox", { name: "Describe la propiedad que buscas" })
            .fill(`Me funciona el primer horario del inmueble ${propertyId}.`);
          await page.getByRole("button", { name: "Enviar mensaje" }).click();
          await read(await proposal);
          await expect.poll(async () => {
            const current = await read(await context.request.get(path));
            const start = current.visit_proposal?.start;
            return Boolean(start && start !== previous);
          }, { timeout: 15_000 }).toBe(true);
        }
        await chooseFirstSlot();
        await expect(button).toBeVisible();
        const start = (await read(await context.request.get(path))).visit_proposal.start;
        const confirmation = `${path}/visits/confirm`;
        let arrived = false;
        let release = () => {};
        const gate = new Promise<void>(resolve => { release = resolve; });
        await page.route(`**${confirmation}`, async route => {
          arrived = true;
          await gate;
          await route.continue();
        });
        const response = page.waitForResponse(r => r.url().endsWith(confirmation) && r.request().method() === "POST");
        return { page, context, button, start, path, chooseFirstSlot, arrived: () => arrived, release, response };
      }));
      expect(contenders[0].start).toBe(contenders[1].start);
      const first = contenders[winner];
      const second = contenders[1 - winner];

      const waiters = () => Number(sql(
        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
        + "AND query LIKE 'SELECT%core_bookingpolicy%FOR UPDATE%'",
      ));
      try {
        await withDatabaseLock("SELECT id FROM core_bookingpolicy WHERE id=1 FOR UPDATE", async () => {
          await Promise.all(contenders.map(contender => contender.button.click()));
          await expect.poll(() => contenders.every(contender => contender.arrived())).toBe(true);
          first.release();
          await expect.poll(waiters).toBe(1);
          second.release();
          await expect.poll(waiters).toBe(2);
          expect(calendarAudit().creates.filter(create => create.summary === calendarTitle)).toEqual([]);
        });
      } finally {
        first.release();
        second.release();
      }

      const { appointment } = await read(await first.response);
      const conflict = await second.response;
      expect(conflict.status()).toBe(422);
      const dialog = second.page.getByRole("dialog", { name: "No pudimos continuar" });
      await expect(dialog.getByText("Ese horario ya no está disponible. Elige otro.")).toBeVisible();
      expect((await read(await second.context.request.get(second.path))).appointments).toEqual([]);
      await expect(first.page.getByText(/^Confirmada ·/)).toBeVisible({ timeout: 12_000 });
      await expect(crm.getByText("1 visitas registradas")).toBeVisible({ timeout: 3_000 });
      expect(crmLoads).toBe(0);
      const visits = await read(await crmContext.request.get("/api/crm/appointments"));
      expect(visits).toHaveLength(1);
      expect(visits[0]).toMatchObject({ id: appointment.id, status: "confirmed" });
      const audit = calendarAudit();
      expect(audit.creates.filter(create => create.summary === calendarTitle))
        .toEqual([{ id: visits[0].observed.id, summary: calendarTitle }]);
      expect(audit.events.filter(event => event.summary === calendarTitle)).toHaveLength(1);

      await dialog.getByRole("button", { name: "Entendido" }).click();
      await second.chooseFirstSlot(second.start);
      await expect(second.button).toBeVisible();
    } finally {
      await Promise.all([...contexts, crmContext].map(context => context.close()));
    }
  });
}

test("A2 conserva las ocupaciones hasta verificar cambios y cancelación", async ({ browser, baseURL }) => {
  test.setTimeout(330_000);
  const prospect = await browser.newContext({ baseURL });
  const advisor = await browser.newContext({ baseURL });
  const title = "Casa E2E cambios de visita";
  try {
    const session = await read(await advisor.request.get("/api/session"));
    const login = await read(await advisor.request.post("/api/auth/login", {
      headers: { "X-CSRFToken": session.csrf_token },
      data: { email: "calendar-changes@maia-e2e.invalid", password: "only-for-maia-e2e" },
    }));
    const headers = { "X-CSRFToken": login.csrf_token };
    const catalog = await read(await prospect.request.get("/api/properties?municipality=Tonal%C3%A1"));
    const property = catalog.results.find((p: { title: string }) => p.title === title);
    expect(property).toBeDefined();
    const website = await prospect.newPage();
    await website.goto(`/propiedades/${property.id}`);
    const interest = website.waitForResponse(r => /\/api\/conversations\/[^/]+\/messages$/.test(r.url())
      && r.request().method() === "POST");
    await website.getByRole("link", { name: /Me interesa esta propiedad/ }).click();
    const { id: conversation } = await read(await interest);
    await verifyContact(website, "Prospecto cambios A2", "+523312345697");
    const channel = `/api/conversations/${conversation}`;
    const crm = await advisor.newPage();
    await crm.goto("/crm");
    await crm.getByRole("button", { name: "Citas", exact: true }).click();

    async function available(day: string) {
      const open: string[] = [];
      let offset: number | null = 0;
      while (offset !== null) {
        const url = `${channel}/visits/options?property_id=${property.id}&day=${day}&offset=${offset}`;
        const page = await read(await prospect.request.get(url));
        open.push(...page.options.map((entry: { start: string }) => new Date(entry.start).toISOString()));
        offset = page.next_offset;
      }
      return open;
    }
    const nextMonday = new Date();
    nextMonday.setUTCDate(nextMonday.getUTCDate() + (8 - nextMonday.getUTCDay()) % 7 + 7);
    const day = nextMonday.toISOString().slice(0, 10);
    const [original, , external, , proposed] = await available(day);
    expect([original, external, proposed].every(Boolean)).toBe(true);
    const create = await read(await advisor.request.post("/api/crm/appointments", {
      headers, data: { conversation_id: conversation, property_id: property.id, start: original,
        request_id: randomUUID(), confirmed: true },
    }));
    const clinic = () => advisor.request.get("/api/crm/appointments").then(read)
      .then(visits => visits.find((a: { id: string }) => a.id === create.id));
    const visitor = () => prospect.request.get(channel).then(read)
      .then(result => result.appointments.find((a: { id: string }) => a.id === create.id));
    async function state(status: string, operation: string, start: string, timeout = 15_000) {
      await expect.poll(async () => {
        const [crmVisit, webVisit] = await Promise.all([clinic(), visitor()]);
        return [crmVisit, webVisit].map(visit => visit && [
          visit.status, visit.operation_status, new Date(visit.start).toISOString(),
        ]);
      }, { timeout }).toEqual([[status, operation, start], [status, operation, start]]);
    }
    const change = (action: string, start?: string) => advisor.request.post(
      `/api/crm/appointments/${create.id}/change`, {
        headers, data: { action, start, request_id: randomUUID(), confirmed: true },
      },
    ).then(read);

    await state("confirmed", "completed", original);
    await crm.getByLabel("Fecha del calendario").fill(day);
    await crm.getByRole("button", { name: new RegExp(title) }).click();
    const drawer = crm.getByRole("complementary", { name: "Detalle de cita" });
    await expect(website.getByRole("region", { name: "Tus visitas" }).getByText(/^Confirmada ·/)).toBeVisible();
    const event = (await clinic()).observed.id;
    calendarControl({
      id: event, start: { dateTime: external },
      end: { dateTime: new Date(Date.parse(external) + 3600_000).toISOString() },
    });
    await change("move", proposed);
    await state("review", "review", original);
    expect((await clinic()).observed.start.dateTime).toBe(external);
    expect(calendarAudit().changes.filter(item => item.id === event)).toEqual([]);
    await expect(drawer.getByText("Requiere revisión", { exact: true })).toBeVisible();
    await expect(website.getByText("El asesor debe revisar esta cita. Conservamos tu solicitud.")).toBeVisible();
    const reviewing = await available(day);
    expect(reviewing).not.toContain(original);
    expect(reviewing).not.toContain(external);

    await change("accept");
    await state("confirmed", "completed", external);
    expect(await available(day)).toContain(original);
    calendarControl({ lose: "PATCH" });
    await change("move", proposed);
    await state("confirmed", "verifying", external);
    await expect(drawer.getByText(/Verificando con Google/)).toBeVisible();
    await expect(website.getByText(/Estamos verificando la operación con Google/)).toBeVisible();
    const moving = await available(day);
    expect(moving).not.toContain(external);
    expect(moving).not.toContain(proposed);
    await state("confirmed", "completed", proposed, 135_000);
    expect(await available(day)).toContain(external);

    calendarControl({ lose: "DELETE" });
    await change("cancel");
    await state("confirmed", "verifying", proposed);
    expect(await available(day)).not.toContain(proposed);
    await state("cancelled", "completed", proposed, 135_000);
    expect(await available(day)).toContain(proposed);
    await expect(drawer.getByText("Cancelada", { exact: true })).toBeVisible();
    await expect(website.getByText(/^Cancelada ·/)).toBeVisible();
    const audit = calendarAudit();
    expect(audit.creates.filter(item => item.id === event)).toHaveLength(1);
    expect(audit.changes.filter(item => item.id === event)).toEqual([
      { id: event, method: "PATCH" }, { id: event, method: "DELETE" },
    ]);
  } finally {
    await Promise.all([prospect.close(), advisor.close()]);
  }
});

test("B2 agrupa dos solicitudes del mismo prospecto y conserva ambas sesiones privadas", async ({ browser, baseURL }) => {
  test.setTimeout(90_000);
  const sessions = await Promise.all([0, 1, 2, 3, 4].map(() => browser.newContext({ baseURL })));
  const [first, second, admin, original, replacement] = sessions;
  try {
    async function staff(context: typeof admin, account: string) {
      const login = await read(await context.request.get("/api/session"));
      const user = await read(await context.request.post("/api/auth/login", {
        headers: { "X-CSRFToken": login.csrf_token },
        data: { email: `${account}@maia-e2e.invalid`, password: "only-for-maia-e2e" },
      }));
      return { "X-CSRFToken": user.csrf_token };
    }
    const headers = await staff(admin, "admin");
    await Promise.all([staff(original, "advisor"), staff(replacement, "calendar-race-a")]);
    const catalog = await read(await first.request.get("/api/properties?municipality=Tonal%C3%A1"));
    const property = catalog.results.find((p: { title: string }) => p.title === "Casa de prueba para visita");
    const phone = "+523321234699";
    async function open(context: typeof first, number: number) {
      const page = await context.newPage();
      await page.goto(`/propiedades/${property.id}`);
      const interest = page.waitForResponse(r => /\/api\/conversations\/[^/]+\/messages$/.test(r.url())
        && r.request().method() === "POST");
      await page.getByRole("link", { name: /Me interesa esta propiedad/ }).click();
      const { id } = await read(await interest);
      await verifyContact(page, `Prospecto B2 ${number}`, phone);
      return { page, context, channel: `/api/conversations/${id}` };
    }
    const left = await open(first, 1);
    const permission = left.page.locator(".contact-registered").getByRole("checkbox");
    await permission.click();
    await expect.poll(() => left.context.request.get(left.channel).then(read)
      .then(data => data.followup_permission)).toBe(true);
    await expect(permission).toBeChecked();

    // Advance the first challenge past the per-number resend window in this database.
    sql(`UPDATE core_phoneverification SET created_at = now() - interval '61 seconds'
      WHERE phone = '${phone}'`);
    const right = await open(second, 2);
    expect((await read(await second.request.get(right.channel))).followup_permission).not.toBe(true);
    expect((await first.request.get(right.channel)).status()).toBe(404);
    expect((await second.request.get(left.channel)).status()).toBe(404);

    await permission.click();
    await expect.poll(() => left.context.request.get(left.channel).then(read)
      .then(data => data.followup_permission)).toBe(false);
    await expect(permission).not.toBeChecked();

    await Promise.all([left, right].map(async ({ page }, index) => {
      await page.getByRole("textbox", { name: "Describe la propiedad que buscas" })
        .fill(`Solicito asesor B2. Mensaje privado de sesión ${index + 1}.`);
    }));
    await Promise.all([left, right].map(({ page }) => page.getByRole("button", { name: "Enviar mensaje" }).click()));
    await expect.poll(async () => await Promise.all([left, right].map(({ context, channel }) =>
      context.request.get(channel).then(read).then(data => data.human_requested))), { timeout: 18_000 })
      .toEqual([true, true]);
    const own = await read(await first.request.get(left.channel));
    const other = await read(await second.request.get(right.channel));
    expect(JSON.stringify(own.messages)).not.toContain("Mensaje privado de sesión 2");
    expect(JSON.stringify(other.messages)).not.toContain("Mensaje privado de sesión 1");

    const leads = await read(await admin.request.get("/api/crm/prospects"));
    const matching = leads.filter((lead: { phone: string }) => lead.phone === phone);
    expect(matching).toHaveLength(1);
    const lead = matching[0];
    const account = await read(await replacement.request.get("/api/session"));
    const response = await admin.request.put(`/api/crm/prospects/${lead.id}`, {
      headers, data: { name: lead.name, advisor_id: account.advisor_id, status: lead.status,
        criteria: lead.criteria, next_step: lead.next_step, automation_paused: lead.automation_paused },
    });
    expect(response.ok(), await response.text()).toBe(true);
    async function tickets(context: typeof admin) {
      const pending = await read(await context.request.get("/api/crm/pending-work"));
      return pending.filter((item: { prospect_id: number; action: string }) =>
        item.prospect_id === lead.id && item.action === "attend");
    }
    expect(await tickets(original)).toEqual([]);
    expect(await tickets(replacement)).toHaveLength(1);
    expect(await tickets(admin)).toEqual(await tickets(replacement));
  } finally {
    await Promise.all(sessions.map(context => context.close()));
  }
});
