/** Normal F4 profile: five independent CRM operators and five observing sessions. */
import { chromium, expect } from "@playwright/test";
import { writeFileSync } from "node:fs";

if (!/^maia-browser-test-\d+$/.test(process.env.MAIA_E2E_PROJECT ?? "")) {
  throw new Error("Ejecuta el perfil en un proyecto aislado de Compose");
}
const rounds = Number(process.env.MAIA_F4_ROUNDS ?? 200);
const output = process.env.MAIA_F4_OUTPUT ?? "/tmp/maia-f4-browser.json";
const browser = await chromium.launch();
const samples = [];
const failures = [];

async function open(title) {
  const context = await browser.newContext({ baseURL: "http://127.0.0.1:13000" });
  const session = await (await context.request.get("/api/session")).json();
  const login = await context.request.post("/api/auth/login", {
    headers: { "X-CSRFToken": session.csrf_token },
    data: { email: "admin@maia-e2e.invalid", password: "only-for-maia-e2e" },
  });
  expect(login.ok()).toBe(true);
  const page = await context.newPage();
  await page.goto("/crm?section=inventory");
  await page.getByRole("searchbox", { name: "Buscar propiedad" }).fill(title);
  const row = page.getByRole("row").filter({ has: page.getByText(title, { exact: true }) });
  await expect(row).toBeVisible({ timeout: 45_000 });
  return { page, row };
}

async function sample(actor, observer, title, published) {
  const oldAction = published ? "Despublicar" : "Publicar";
  const newState = published ? "No publicada" : "Publicada";
  await actor.row.getByRole("button", { name: `${oldAction} ${title}`, exact: true }).click();
  const confirm = actor.page.getByRole("button", { name: "Confirmar", exact: true });
  await observer.row.locator(".status-pill").evaluate((status, expected) => {
    window.f4Seen = new Promise(resolve => {
      const observer = new MutationObserver(() => {
        if (status.closest("tr")?.querySelector(".status-pill")?.textContent.trim() === expected) {
          observer.disconnect();
          resolve(Date.now());
        }
      });
      observer.observe(status.closest("tr"), { childList: true, characterData: true, subtree: true });
    });
  }, newState);
  await confirm.evaluate(button => {
    window.f4Click = new Promise(resolve => {
      button.addEventListener("click", () => {
        const started = Date.now();
        const observer = new MutationObserver(() => {
          if (!button.isConnected) {
            observer.disconnect();
            resolve({ started, reaction: Date.now() - started });
          }
        });
        observer.observe(button.closest("section"), { childList: true, subtree: true });
      }, { once: true, capture: true });
    });
  });
  const received = actor.page.waitForResponse(r => r.request().method() === "PATCH"
    && new URL(r.url()).pathname.endsWith("/publication")).then(response => ({
    status: response.status(), at: Date.now(),
  }));
  await confirm.click();
  const http = await received;
  expect(http.status).toBe(200);
  await expect(observer.row.locator(".status-pill")).toHaveText(newState, { timeout: 12_000 });
  const [click, seen] = await Promise.all([
    actor.page.evaluate(() => window.f4Click),
    observer.page.evaluate(() => window.f4Seen),
  ]);
  return { reaction_ms: click.reaction, http_ms: http.at - click.started,
    propagation_ms: Math.max(0, seen - http.at) };
}

function stats(key) {
  const data = samples.map(row => row[key]).sort((a, b) => a - b);
  return data.length ? { p99_ms: data[Math.ceil(data.length * .99) - 1], worst_ms: data.at(-1) } : {};
}

function checkpoint() {
  const summary = { expected: 5 * rounds, samples: samples.length, failures,
    reaction: stats("reaction_ms"), http: stats("http_ms"), propagation: stats("propagation_ms") };
  writeFileSync(output, JSON.stringify({ summary, samples }, null, 2));
  return summary;
}

try {
  const pairs = await Promise.all(Array.from({ length: 5 }, async (_, index) => {
    const title = `Casa F4 ${String(index).padStart(4, "0")}`;
    const [actor, observer] = await Promise.all([open(title), open(title)]);
    return { index, title, actor, observer };
  }));
  await Promise.all(pairs.map(async ({ index, title, actor, observer }) => {
    let published = true;
    for (let round = -2; round < rounds; round++) {
      try {
        const result = await sample(actor, observer, title, published);
        published = !published;
        if (round >= 0) samples.push({ pair: index, round, ...result });
      } catch (error) {
        failures.push({ pair: index, round, error: String(error) });
        break;
      }
      if ((round + 1) % 25 === 0 && round >= 0) {
        console.log(`Par ${index}: ${round + 1}`, JSON.stringify(checkpoint()));
      }
    }
  }));
} finally {
  console.log(JSON.stringify(checkpoint()));
  await browser.close();
}
if (failures.length || samples.length !== 5 * rounds
    || stats("reaction_ms").p99_ms >= 1000 || stats("propagation_ms").p99_ms > 3000) {
  process.exitCode = 1;
}
