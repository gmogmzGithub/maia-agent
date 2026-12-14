import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type Response } from "@playwright/test";

async function read(response: APIResponse | Response) {
  expect(response.ok(), `HTTP ${response.status()} ${response.url()} ${await response.text()}`).toBeTruthy();
  return response.json();
}

type CalendarAudit = {
  creates: { id: string; summary: string }[];
  events: { id: string; summary: string; start: { dateTime: string }; end: { dateTime: string } }[];
  lookups: string[];
};

function calendarAudit(): CalendarAudit {
  const project = process.env.MAIA_E2E_PROJECT;
  if (!project?.startsWith("maia-browser-test-")) throw new Error("Ejecuta el lanzador del laboratorio");
  return JSON.parse(execFileSync("docker", [
    "compose", "--env-file", "/dev/null", "-f", "compose.e2e.yaml", "-p", project,
    "exec", "-T", "model", "python", "-c",
    "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8080/audit/calendar', timeout=5).read().decode())",
  ], { cwd: "..", encoding: "utf8", timeout: 10_000 }));
}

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
      await website.getByLabel("Municipio").fill(municipality);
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

      const contact = website.locator("form.contact-card");
      await contact.getByRole("textbox", { name: "Celular", exact: true }).fill(phone);
      await contact.getByLabel(/Nombre/).fill(person);
      await expect(contact.getByRole("checkbox", { name: /recibir seguimiento/ })).not.toBeChecked();
      await contact.getByRole("button", { name: "Revisar número" }).click();
      await contact.getByRole("button", { name: "Generar código de prueba" }).click();
      const code = contact.getByLabel("Código de prueba");
      await expect(code).toHaveText(/^\d{6}$/);
      await contact.getByLabel("Código de seis dígitos").fill(await code.innerText());
      await contact.getByRole("button", { name: "Verificar celular", exact: true }).click();
      await website.getByText("Mi contacto y preferencias de WhatsApp", { exact: true }).click();
      await expect(website.getByText(/Contacto registrado en modo de prueba/)).toBeVisible();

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
