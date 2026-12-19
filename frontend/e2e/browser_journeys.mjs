import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { chromium, expect } from "@playwright/test";

const project = process.env.MAIA_E2E_PROJECT ?? "";
const mode = process.env.MAIA_F4_JOURNEY;
const reconnect = mode === "capture-reconnect";
const stress = mode === "capture-auto-stress" || mode === "visit-stress";
const automatic = mode === "capture-auto" || mode === "capture-auto-stress";
const journey = mode === "visit" || mode === "visit-stress" ? "visit" : "capture";
const pairCount = stress ? 50 : 5;
const rounds = Number(process.env.MAIA_F4_ROUNDS ?? (stress ? 2 : 200));
const observationTimeout = stress ? 45_000 : 12_000;
const output = process.env.MAIA_F4_OUTPUT ?? `/tmp/maia-f4-${mode}.json`;
if (!/^maia-browser-test-\d+$/.test(project)
    || !["capture", "capture-reconnect", "capture-auto", "capture-auto-stress", "visit", "visit-stress"].includes(mode)
    || !Number.isInteger(rounds) || rounds < 1 || rounds > 200) {
  throw new Error("El perfil requiere un proyecto aislado y entre 1 y 200 rondas por pareja");
}

const origin = "http://127.0.0.1:13000";
const samples = [];
const failures = [];
let mapFallbacks = 0;
const browser = await chromium.launch();

function compose(...args) {
  return execFileSync("docker", ["compose", "--env-file", "/dev/null", "-f", "../compose.e2e.yaml",
    "-p", project, ...args], { input: readFileSync("e2e/f4_journey_seed.py"), encoding: "utf-8" });
}

function fixture(env = {}) {
  const args = Object.entries({ MAIA_F4_JOURNEY: journey, MAIA_F4_ROUNDS: rounds,
    MAIA_F4_AUTOMATIC: Number(automatic), MAIA_F4_STRESS: Number(stress),
    MAIA_F4_CASES: process.env.MAIA_F4_CASES ?? rounds, ...env })
    .flatMap(([key, value]) => ["-e", `${key}=${value}`]);
  const line = compose("exec", "-T", ...args, "backend", "python", "manage.py", "shell")
    .split("\n").find(value => value.startsWith("F4 "));
  return JSON.parse(line.slice(3));
}

async function context() {
  const ctx = await browser.newContext({ baseURL: origin });
  await ctx.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort());
  return ctx;
}

async function login(ctx, email, owner = false) {
  const session = await (await ctx.request.get("/api/session")).json();
  const result = await ctx.request.post(owner ? "/api/capture/account" : "/api/auth/login", {
    headers: { "X-CSRFToken": session.csrf_token },
    data: { action: "login", email, password: "only-for-maia-e2e" },
  });
  expect(result.ok(), `Sesión HTTP ${result.status()}`).toBe(true);
}

async function observe(page, container, selector, title, status) {
  await page.locator(container).evaluate((root, { selector, title, status }) => {
    const found = () => [...root.querySelectorAll(selector)].some(element =>
      element.querySelector("strong")?.textContent === title &&
      (!status || element.textContent.includes(status)) && element.getClientRects().length > 0);
    if (found()) throw new Error("El cambio ya figuraba antes del clic");
    window.f4Seen = null;
    const observer = new MutationObserver(() => {
      if (!found()) return;
      window.f4Seen = Date.now();
      observer.disconnect();
    });
    observer.observe(root, { childList: true, attributes: true, characterData: true, subtree: true });
  }, { selector, title, status });
}

async function measure(button, actor, observer, path) {
  await button.evaluate(element => {
    window.f4Click = null;
    element.addEventListener("click", () => {
      const started = Date.now();
      const observer = new MutationObserver(() => {
        if (element.isConnected && !element.disabled) return;
        window.f4Click = { started, reaction_ms: Date.now() - started };
        observer.disconnect();
      });
      observer.observe(element.parentElement, { childList: true, attributes: true, subtree: true });
    }, { capture: true, once: true });
  });
  const received = actor.waitForResponse(r => r.request().method() === "POST"
    && new URL(r.url()).pathname === path).then(response => ({ response, at: Date.now() }));
  await button.click();
  const { response, at } = await received;
  expect(response.ok(), `HTTP ${response.status()} ${await response.text()}`).toBe(true);
  await Promise.all([
    actor.waitForFunction(() => window.f4Click, null, { timeout: observationTimeout }),
    observer.waitForFunction(() => window.f4Seen, null, { timeout: observationTimeout }),
  ]);
  const [{ started, reaction_ms }, seen] = await Promise.all([
    actor.evaluate(() => window.f4Click),
    observer.evaluate(() => window.f4Seen),
  ]);
  return { reaction_ms, http_ms: at - started, propagation_ms: Math.max(0, seen - at), http_at: at };
}

async function measureReconnect(pair, item, round, button) {
  const { actor, observer, observerContext } = pair;
  await observer.getByRole("tab", { name: /^En proceso/ }).click();
  const queue = observer.getByRole("tabpanel", { name: /^En proceso/ });
  await queue.getByRole("button", { name: new RegExp(item.title) }).click();
  await observer.getByRole("button", { name: "Corregir información", exact: true }).click();
  await expect(observer.getByText(/El mapa no está disponible en este momento/).first()).toBeVisible();
  const title = observer.getByLabel("Título", { exact: true });
  const pending = `Edición local de ${item.title}`;
  await title.fill(pending);
  await observerContext.setOffline(true);
  await observer.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(observer.getByLabel("Inventario: conteo no disponible")).toBeVisible({ timeout: 12_000 });

  const response = actor.waitForResponse(r => r.request().method() === "POST"
    && new URL(r.url()).pathname === `/api/capture/requests/${item.id}`);
  await button.click();
  expect((await response).status()).toBe(200);
  await expect(title).toHaveValue(pending);
  const reconnectAt = Date.now();
  await observerContext.setOffline(false);
  await observer.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(observer.getByRole("button", { name: `Inventario: ${round + 1} pendientes`, exact: true }))
    .toBeVisible({ timeout: 12_000 });
  const recovery_ms = Date.now() - reconnectAt;
  await expect(title).toHaveValue(pending);

  const cancelAt = Date.now();
  await observer.getByRole("button", { name: "Cancelar", exact: true }).click();
  await observer.getByRole("tab", { name: /^Por atender/ }).click();
  const ready = observer.getByRole("tabpanel", { name: /^Por atender/ })
    .getByRole("button", { name: new RegExp(`${item.title}.*Lista para publicar`) });
  await expect(ready).toBeVisible({ timeout: 12_000 });
  const review_ms = Date.now() - cancelAt;

  const saved = await observerContext.request.get(`/api/crm/captures/${item.id}`);
  expect(saved.ok()).toBe(true);
  expect(await saved.json()).toMatchObject({ status: "accepted", data: { title: item.title } });
  return { recovery_ms, review_ms };
}

async function take(pair, item, round) {
  const { actor, observer } = pair;
  if (journey === "capture") {
    await actor.goto(`/propietarios?capture=${item.id}`);
    await actor.getByLabel(/He leído y acepto el contrato/).check();
    await actor.waitForFunction(() => {
      const photos = [...document.querySelectorAll(".capture-photo-grid img")];
      return photos.length === 5 && photos.every(photo => photo.complete && photo.naturalWidth > 0);
    }, null, { timeout: observationTimeout });
    const accept = actor.getByRole("button", { name: "Aceptar exclusividad", exact: true });
    if (reconnect) return measureReconnect(pair, item, round, accept);
    await observe(observer, "#capture-results", ".capture-list-item", item.title,
      automatic ? "Publicada" : "Lista para publicar");
    const timing = await measure(accept, actor, observer, `/api/capture/requests/${item.id}`);
    if (automatic) await expect(actor.getByText(/Tu propiedad ya está publicada/i).first()).toBeVisible({ timeout: observationTimeout });
    else await expect(actor.getByText("Exclusividad aceptada", { exact: true }).first()).toBeVisible();
    return timing;
  }
  await actor.evaluate(id => localStorage.setItem("maia-conversation", id), item.id);
  await actor.reload();
  await observer.getByLabel("Fecha del calendario").fill(item.day);
  const button = actor.getByRole("button", { name: "Confirmar visita", exact: true });
  await expect(button).toBeEnabled({ timeout: stress ? observationTimeout : 15_000 });
  await observe(observer, ".visit-calendar", ".calendar-event.status-confirmed", item.title);
  const timing = await measure(button, actor, observer, `/api/conversations/${item.id}/visits/confirm`);
  await expect(actor.getByRole("region", { name: "Tus visitas" }).getByText(/^Confirmada ·/)).toBeVisible({
    timeout: observationTimeout,
  });
  return timing;
}

function stats(key) {
  const values = samples.flatMap(row => row[key] == null ? [] : [row[key]]).sort((a, b) => a - b);
  return values.length ? { p99_ms: values[Math.ceil(values.length * .99) - 1], worst_ms: values.at(-1) } : {};
}

function checkpoint(audit) {
  const summary = { journey: mode, expected: pairCount * rounds, samples: samples.length, failures, audit,
    sessions: 2 * pairCount,
    ...(stress ? { observation_timeout_ms: observationTimeout } : {}),
    ...(reconnect ? { expected_map_fallbacks: mapFallbacks } : {}),
    reaction: stats("reaction_ms"), http: stats("http_ms"), propagation: stats("propagation_ms"),
    provider: stats("provider_ms"), worker: stats("worker_ms"), recovery: stats("recovery_ms"), review: stats("review_ms") };
  writeFileSync(output, JSON.stringify({ summary, samples }, null, 2));
  console.log(JSON.stringify(summary));
  return summary;
}

let summary;
try {
  const pairs = await Promise.all(Array.from({ length: pairCount }, async (_, index) => ({
    index, actorContext: await context(), observerContext: await context(), failed: false,
  })));
  let sessionKeys = [];
  if (journey === "visit") {
    await Promise.all(pairs.map(async pair => {
      const response = await pair.actorContext.request.get("/api/session");
      expect(response.ok(), `Sesión prospecto ${pair.index}: HTTP ${response.status()}`).toBe(true);
    }));
    sessionKeys = await Promise.all(pairs.map(async pair =>
      (await pair.actorContext.cookies()).find(cookie => cookie.name === "sessionid").value));
  }
  const seeded = fixture({ MAIA_F4_SESSIONS: JSON.stringify(sessionKeys) });
  const cases = stress ? seeded.map(pair => pair.cases) : seeded;
  await Promise.all(pairs.map(async pair => {
    const { index, actorContext, observerContext } = pair;
    if (stress) {
      const { owner, advisor } = seeded[index].sessions;
      await observerContext.addCookies([{ name: "sessionid", value: advisor, url: origin }]);
      if (owner) await actorContext.addCookies([{ name: "sessionid", value: owner, url: origin }]);
    } else {
      await login(observerContext, `f4-advisor-${index}@maia-e2e.invalid`);
      if (journey === "capture") await login(actorContext, `f4-owner-${index}@maia-e2e.invalid`, true);
    }
    pair.actor = await actorContext.newPage();
    pair.observer = await observerContext.newPage();
    if (stress) {
      pair.actor.setDefaultTimeout(observationTimeout);
      pair.observer.setDefaultTimeout(observationTimeout);
    }
    if (reconnect) {
      await pair.observer.route(`${origin}/api/location/map-session`, async route => {
        if (route.request().method() !== "POST") return route.fallback();
        mapFallbacks++;
        await route.fulfill({ status: 503, json: { detail: "El mapa todavía no está disponible." } });
      });
    }
    for (const page of [pair.actor, pair.observer]) {
      page.on("response", response => {
        const path = new URL(response.url()).pathname;
        if (reconnect && page === pair.observer && path === "/api/location/map-session"
            && response.request().method() === "POST" && response.status() === 503) return;
        if (path.startsWith("/api/") && response.status() >= 400) {
          failures.push({ pair: index, http: response.status(), method: response.request().method(), path,
            ...(stress ? { at: new Date().toISOString(), server: response.headers().server ?? null } : {}) });
        }
      });
    }
    await pair.observer.goto("/crm");
    if (journey === "capture") {
      await pair.observer.getByRole("button", { name: /^Solicitudes de captación/ }).click();
      await pair.observer.getByRole("tab", { name: automatic ? /^Todas\b/ : /^Por atender/ }).click();
    } else {
      await pair.actor.goto("/");
      await pair.observer.getByRole("button", { name: "Citas", exact: true }).click();
      await pair.observer.getByRole("button", { name: "Día", exact: true }).click();
    }
    pair.observer.on("framenavigated", frame => {
      if (frame === pair.observer.mainFrame()) failures.push({ pair: index, error: "La sesión observadora navegó" });
    });
  }));
  // Proposals keep their real ten-minute expiry. Prepare at most 25 cases per pair ahead of time.
  for (let start = 0; start < rounds + 2; start += 25) {
    const end = Math.min(start + 25, rounds + 2);
    if (journey === "visit") {
      fixture({ MAIA_F4_BATCH: JSON.stringify(cases.flatMap(rows => rows.slice(start, end).map(row => row.id))) });
    }
    await Promise.all(pairs.filter(pair => !pair.failed).map(async pair => {
      for (let round = start; round < end; round++) {
        const item = cases[pair.index][round];
        try {
          const timing = await take(pair, item, round);
          if (round >= 2) samples.push({ pair: pair.index, round: round - 2, id: item.id, title: item.title, ...timing });
        } catch (error) {
          failures.push({ pair: pair.index, round: round - 2, error: String(error) });
          pair.failed = true;
          break;
        }
      }
    }));
    checkpoint();
  }

  const auditStarted = Date.now();
  let ledger = fixture({ MAIA_F4_VERIFY: "1" });
  const expected = pairCount * (rounds + 2);
  if (reconnect && mapFallbacks < expected) {
    failures.push({ error: "Faltan ediciones con alternativa manual del mapa" });
  }
  if (journey === "visit") {
    for (let retry = 0; retry < 5 && ledger.work_remaining; retry++) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      ledger = fixture({ MAIA_F4_VERIFY: "1" });
    }
    const provider = JSON.parse(compose("exec", "-T", "model", "python", "-c",
      "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8080/audit/calendar', timeout=5).read().decode())"));
    const ids = new Map(provider.creates.map(event => [event.summary, event.id]));
    for (const row of samples) {
      const accepted = provider.accepted_ms[ids.get(`Maia · ${row.title}`)];
      if (accepted == null) failures.push({ title: row.title, error: "Falta recepción del proveedor" });
      else row.provider_ms = accepted - (row.http_at - row.http_ms);
    }
    const confirmed = new Set(ledger.confirmed);
    if ([ledger.operations, ledger.completed, confirmed.size, provider.creates.length, ids.size,
      provider.events.length, ledger.jobs_succeeded].some(count => count !== expected)
      || ledger.work_remaining !== 0 || !ledger.jobs_match
      || provider.events.some(event => !confirmed.has(event.id))
      || provider.creates.some(event => !confirmed.has(event.id))) {
      failures.push({ error: "La bitácora de citas no concilia con Calendar" });
    }
    summary = checkpoint({ ...ledger, confirmed: confirmed.size, creates: provider.creates.length,
      events: provider.events.length, observed_drain_ms: Date.now() - auditStarted });
  } else if (automatic) {
    for (let retry = 0; retry < 5 && (!ledger.notices_match || ledger.work_remaining); retry++) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      ledger = fixture({ MAIA_F4_VERIFY: "1" });
    }
    const { published_ms: finished, ...audit } = ledger;
    for (const row of samples) {
      if (finished[row.id] == null) failures.push({ title: row.title, error: "Falta evento de publicación automática" });
      else row.worker_ms = finished[row.id] - (row.http_at - row.http_ms);
    }
    if ([audit.agreements, audit.published, audit.visible, audit.jobs_succeeded].some(value => value !== expected)
      || audit.accepted !== 0 || audit.work_remaining !== 0 || audit.notices !== 3 * expected
      || !audit.events_match || !audit.jobs_match || !audit.notices_match) {
      failures.push({ error: "No concilian los acuerdos, publicaciones, trabajos o avisos" });
    }
    summary = checkpoint({ ...audit, observed_drain_ms: Date.now() - auditStarted });
  } else {
    if (ledger.agreements !== expected || ledger.accepted !== expected) {
      failures.push({ error: "La bitácora de acuerdos no concilia" });
    }
    summary = checkpoint(ledger);
  }
} finally {
  await browser.close();
}
const meetsTiming = reconnect
  ? summary.recovery.p99_ms <= 3000 && summary.review.p99_ms <= 3000
  : summary.reaction.p99_ms < 1000 && summary.propagation.p99_ms <= 3000;
if (failures.length || samples.length !== pairCount * rounds || (!stress && !meetsTiming)) {
  process.exitCode = 1;
}
