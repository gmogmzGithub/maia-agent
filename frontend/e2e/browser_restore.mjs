import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { chromium, expect } from "@playwright/test";

const record = JSON.parse(readFileSync(0, "utf8"));
const { origin } = record;
if (new URL(origin).hostname !== "127.0.0.1") {
  throw new Error("La recuperación requiere un proxy local desechable");
}

const browser = await chromium.launch();
try {
  async function restoredPage(cookies) {
    const context = await browser.newContext({ baseURL: origin });
    await context.route("**/*", route => new URL(route.request().url()).origin === origin
      ? route.continue() : route.abort());
    await context.addCookies(Object.entries(cookies).map(([name, value]) => ({ name, value, url: origin })));
    return context.newPage();
  }

  const owner = await restoredPage(record.owner_session);
  await owner.goto("/propietarios");
  await expect(owner.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
  await owner.getByRole("button", { name: record.resumed_title }).click();
  await expect(owner.getByRole("button", { name: /Mis propiedades/ })).toBeVisible();
  const draft = await owner.request.get(`/api/capture/requests/${record.capture}`);
  expect(draft.ok()).toBe(true);
  const capture = await draft.json();
  expect(capture.data.title).toBe(record.resumed_title);
  if (record.latest_photo) {
    const photo = await owner.request.get(record.latest_photo.url);
    expect(photo.status()).toBe(200);
    expect(createHash("sha256").update(await photo.body()).digest("hex")).toBe(record.latest_photo.sha256);
  }
  const partial = await owner.request.get(capture.video.url, { headers: { Range: "bytes=0-31" } });
  expect(partial.status()).toBe(206);
  expect(await partial.body()).toHaveLength(32);
  const video = await owner.request.get(capture.video.url);
  expect(video.status()).toBe(200);
  expect(createHash("sha256").update(await video.body()).digest("hex")).toBe(record.video_sha256);

  const prospect = await restoredPage({ [record.session_cookie]: record.prospect_session });
  await prospect.addInitScript(conversation => localStorage.setItem("maia-conversation", conversation), record.conversation);
  await prospect.goto("/#conversacion");
  const visits = prospect.getByRole("region", { name: "Tus visitas" });
  await expect(visits.getByText(record.property_title, { exact: true })).toHaveCount(1);
  await expect(visits.getByText(/Confirmada/)).toBeVisible();
  const conversation = await prospect.request.get(`/api/conversations/${record.conversation}`);
  expect(conversation.ok()).toBe(true);
  const appointments = (await conversation.json()).appointments;
  expect(appointments).toHaveLength(1);
  const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Mexico_City" })
    .format(new Date(appointments[0].start));

  const advisor = await restoredPage({ [record.session_cookie]: record.advisor_session });
  await advisor.goto("/crm");
  await advisor.getByRole("button", { name: "Citas", exact: true }).click();
  await expect(advisor.getByRole("heading", { name: "Agenda del equipo" })).toBeVisible();
  await advisor.getByLabel("Fecha del calendario").fill(day);
  await advisor.getByRole("button", { name: record.property_title }).click();
  const detail = advisor.getByRole("complementary", { name: "Detalle de cita" });
  await expect(detail.getByRole("heading", { name: record.property_title })).toBeVisible();
  await expect(detail.getByText(/Confirmada/)).toBeVisible();
  const agenda = await advisor.request.get("/api/crm/appointments");
  expect(agenda.ok()).toBe(true);
  expect((await agenda.json()).map(appointment => appointment.id)).toEqual([appointments[0].id]);

  const stranger = await restoredPage({});
  expect((await stranger.request.get(`/api/conversations/${record.conversation}`)).status()).toBe(401);
  expect((await stranger.request.get("/api/session")).ok()).toBe(true);
  expect((await stranger.request.get(`/api/conversations/${record.conversation}`)).status()).toBe(404);
  expect((await stranger.request.get(capture.video.url)).status()).toBe(404);
  if (record.latest_photo) {
    expect((await stranger.request.get(record.latest_photo.url)).status()).toBe(404);
  }
  console.log("Chromium a través del proxy restaurado: borrador retomado, una cita confirmada y acceso ajeno rechazado");
} finally {
  await browser.close();
}
