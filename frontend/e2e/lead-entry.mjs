// Run against the private mobile lab using its origin and HTTP credentials.
import { readFile, appendFile } from "node:fs/promises";
import { join } from "node:path";
import { randomUUID } from "node:crypto";
import { chromium, webkit, devices, expect } from "@playwright/test";

const [directory, ledger] = process.argv.slice(2);
const read = async (name) => (await readFile(join(directory, name), "utf8")).trim();
const baseURL = await read("origin");
const httpCredentials = { username: "maia", password: await read("wifi-password") };
const staffCredentials = JSON.parse(await read("admin.json"));
const engines = [await chromium.launch(), await webkit.launch()];
const staff = await engines[0].newContext({ baseURL, httpCredentials, ignoreHTTPSErrors: true });
async function json(response) {
  expect(response.ok(), `HTTP ${response.status()} ${new URL(response.url()).pathname}`).toBe(true);
  return response.json();
}
try {
  const session = await json(await staff.request.get("/api/session"));
  await json(await staff.request.post("/api/auth/login", {
    headers: { "X-CSRFToken": session.csrf_token, Origin: baseURL }, data: staffCredentials,
  }));
  for (const [via, engine, profile] of [
    ["website", engines[0], {}], ["Android", engines[0], devices["Pixel 7"]],
    ["iPhone", engines[1], devices["iPhone 13"]], ["enlace Instagram", engines[1], devices["iPhone 13"]],
  ]) {
    const id = randomUUID();
    await appendFile(ledger, JSON.stringify({ id, via, event: "planned" }) + "\n");
    const instagram = via === "enlace Instagram";
    const client = await engine.newContext({
      ...profile, ...(instagram ? { userAgent: profile.userAgent + " Instagram" } : {}),
      baseURL, httpCredentials, ignoreHTTPSErrors: true,
    });
    try {
      const page = await client.newPage();
      if (instagram) {
        const source = "https://www.instagram.com/maia-laboratorio/";
        const target = new URL("/propiedades/1?utm_source=instagram", baseURL);
        await page.route(source, route => route.fulfill({
          contentType: "text/html",
          body: `<a href="${target.href}">Ver propiedad en Maia</a>`,
        }));
        await page.goto(source);
        await page.getByRole("link", {name: "Ver propiedad en Maia"}).click();
        expect(page.url()).toBe(target.href);
        expect(await page.evaluate(() => document.referrer)).toMatch(/^https:\/\/www\.instagram\.com\//);
      } else {
        await page.goto("/propiedades/1");
      }
      const sent = page.waitForResponse(r => r.request().method() === "POST"
        && /\/conversations\/[^/]+\/messages$/.test(new URL(r.url()).pathname));
      await page.getByRole("link", { name: /Me interesa esta propiedad/ }).click();
      const conversation = (await json(await sent)).id;
      const text = `Consultar horarios para el inmueble 1. Referencia de prueba ${id}.`;
      await page.getByRole("textbox", { name: "Describe la propiedad que buscas" }).fill(text);
      await page.getByRole("button", { name: "Enviar mensaje" }).click();
      const readThread = async () => json(await client.request.get(`/api/conversations/${conversation}`));
      await expect.poll(async () => {
        const thread = await readThread();
        const i = thread.messages.findIndex(m => m.role === "user" && m.text === text);
        return i >= 0 && !thread.processing && thread.messages.slice(i + 1).some(m => m.role === "assistant" && !m.is_error);
      }, { timeout: 60000 }).toBe(true);
      const thread = await readThread();
      const reply = thread.messages.at(-1).text;
      await expect(page.getByText(reply, { exact: true }).last()).toBeVisible();
      const crm = await json(await staff.request.get(`/api/crm/conversations/${conversation}`));
      expect(crm.messages.filter(m => m.text === text)).toHaveLength(1);
      expect(crm.messages.some(m => m.text === reply && m.role === "assistant")).toBe(true);
      await appendFile(ledger, JSON.stringify({ id, via, conversation, reply, event: "reconciled" }) + "\n");
      console.log(via, conversation, reply);
    } catch (error) {
      await appendFile(ledger, JSON.stringify({ id, via, error: error.message, event: "failed" }) + "\n");
      process.exitCode = 1;
    } finally {
      await client.close();
    }
  }
} finally {
  await Promise.all(engines.map(engine => engine.close()));
}
