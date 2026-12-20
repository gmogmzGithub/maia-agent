import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type APIResponse } from "@playwright/test";
import { sql } from "./lab";

async function read(response: APIResponse) {
  expect(response.ok(), `HTTP ${response.status()} ${new URL(response.url()).pathname}`).toBe(true);
  return response.json();
}

test("el asesor responde desde CRM y el prospecto ve la respuesta en su chat abierto", async ({ browser, page, baseURL }) => {
  const staff = await browser.newContext({ baseURL });
  try {
    const csrf = await read(await staff.request.get("/api/session"));
    await read(await staff.request.post("/api/auth/login", {
      headers: { "X-CSRFToken": csrf.csrf_token },
      data: { email: "admin@maia-e2e.invalid", password: "only-for-maia-e2e" },
    }));
    await page.goto("/");
    const input = page.getByRole("textbox", { name: "Describe la propiedad que buscas" });
    await input.fill("Solicito asesor B2 para buscar una casa.");
    const incoming = page.waitForResponse(r => r.request().method() === "POST" && /\/messages$/.test(r.url()));
    await page.getByRole("button", { name: "Enviar mensaje" }).click();
    const id = (await (await incoming).json()).id;
    const crm = await staff.newPage();
    await expect.poll(async () => (await read(await staff.request.get(`/api/crm/conversations/${id}`))).human_requested, { timeout: 15000 })
      .toBe(true);
    await crm.goto(`/crm?conversation=${id}`);
    const reply = "Soy tu asesora. ¿Prefieres visitar la casa el viernes?";
    await crm.getByLabel("Respuesta del asesor").fill(reply);
    await crm.getByRole("button", { name: "Enviar respuesta" }).click();
    await expect(page.locator(".chat-message").filter({ hasText: reply }).getByText("Asesor", { exact: true }))
      .toBeVisible({ timeout: 15000 });

    const propertyId = sql("SELECT id FROM core_property WHERE title='Casa E2E con agenda'");
    await input.fill(`Consultar horarios para el inmueble ${propertyId}.`);
    await page.getByRole("button", { name: "Enviar mensaje" }).click();
    await expect(page.getByText("Hay un horario disponible.", { exact: true })).toBeVisible({ timeout: 15000 });
    expect(id).toMatch(/^[\da-f-]{36}$/);
    expect(sql(`UPDATE core_unconfirmedvisit SET due_at=now()-interval '1 minute'
      WHERE conversation_id='${id}' RETURNING id`)).toMatch(/\d/);
    await crm.goto("/crm");
    const task = crm.locator("article").filter({ hasText: "Visita sin confirmar." });
    await expect(task).toHaveCount(1);
    await expect(task).toContainText("Permiso de seguimiento: no");
    await task.getByLabel("Resultado de la revisión").fill("Sin permiso para contactar. Se espera su regreso.");
    await task.getByRole("button", { name: "Marcar visita como revisada" }).click();
    await expect(task).toHaveCount(0, { timeout: 15000 });
  } finally { await staff.close(); }
});

test("100 consultas concurrentes conservan texto, sesión, respuesta y traspaso", async ({ playwright, baseURL }) => {
  test.setTimeout(240_000);
  const staff = await playwright.request.newContext({ baseURL });
  const contexts: { http: APIRequestContext; id: string; headers: Record<string,string>; lead: {key:string; text:string} }[] = [];
  const leads = Array.from({ length: 100 }, (_, i) => ({
    key: randomUUID(), text: `Solicito asesor B2. ${["Quiero rentar", "Busco casa", "Tengo una pregunta"][i % 3]}. Caso ${i}.`,
  }));
  try {
    const csrf = await read(await staff.get("/api/session"));
    await read(await staff.post("/api/auth/login", { headers: { "X-CSRFToken": csrf.csrf_token },
      data: { email: "admin@maia-e2e.invalid", password: "only-for-maia-e2e" } }));
    for (const lead of leads) {
      const http = await playwright.request.newContext({ baseURL });
      const headers = { "X-CSRFToken": (await read(await http.get("/api/session"))).csrf_token };
      const { id } = await read(await http.post("/api/conversations", { headers, data: {} }));
      contexts.push({ http, id, headers, lead });
    }
    await Promise.all(contexts.map(async ({ http, id, headers, lead }) => {
      await read(await http.post(`/api/conversations/${id}/messages`, { headers,
        data: { client_message_id: lead.key, text: lead.text } }));
    }));
    await expect.poll(async () => {
      const requests = await read(await staff.get("/api/crm/requests"));
      return contexts.filter(({id}) => requests.some((r: {id: string}) => r.id === id)).length;
    }, { timeout: 170000, intervals: [2000] }).toBe(100);
    for (const { http, id, lead } of contexts) {
      const path = `/api/conversations/${id}`;
      await expect.poll(async () => (await read(await http.get(path))).processing).toBe(false);
      const thread = await read(await http.get(path));
      expect(thread.messages.filter((m: {role:string}) => m.role === "user").map((m: {text:string}) => m.text)).toEqual([lead.text]);
      expect(thread.messages.filter((m: {role:string;is_error:boolean}) => m.role === "assistant" && !m.is_error)).toHaveLength(1);
      const crm = await read(await staff.get(`/api/crm/conversations/${id}`));
      expect(crm.messages.map((m: {id:number}) => m.id)).toEqual(thread.messages.map((m: {id:number}) => m.id));
    }
    expect((await contexts[0].http.get(`/api/conversations/${contexts[1].id}`)).status()).toBe(404);
  } finally {
    await Promise.all(contexts.map(({http}) => http.dispose()));
    await staff.dispose();
  }
});
