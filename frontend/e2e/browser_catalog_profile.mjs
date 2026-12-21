/** R05-06 across ten Chromium sessions, using the isolated F4 inventory. */
import { writeFileSync } from "node:fs";
import { chromium, expect } from "@playwright/test";

if (!/^maia-browser-test-\d+$/.test(process.env.MAIA_E2E_PROJECT ?? "")) {
  throw new Error("Ejecuta el perfil en un proyecto aislado de Compose");
}
const rounds = Number(process.env.MAIA_F4_ROUNDS ?? 100);
if (!Number.isInteger(rounds) || rounds < 1) throw new Error("Número de rondas inválido");
const output = process.env.MAIA_F4_OUTPUT ?? "/tmp/maia-catalog-browser.json";
const origin = "http://127.0.0.1:13000";
const browser = await chromium.launch();
const samples = [];
const failures = [];

function stats(action) {
  const times = samples.map(row => row[action]).sort((a, b) => a - b);
  return times.length ? { p99_ms: times[Math.ceil(times.length * 0.99) - 1],
    worst_ms: times.at(-1) } : {};
}

function checkpoint() {
  const summary = { expected: 10 * rounds, samples: samples.length, failures,
    search: stats("search_ms"), pagination: stats("pagination_ms"), empty: stats("empty_ms") };
  writeFileSync(output, JSON.stringify({ summary, samples }, null, 2));
  console.log(JSON.stringify(summary));
}

async function open() {
  const context = await browser.newContext({ baseURL: origin });
  await context.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort());
  const page = await context.newPage();
  page.setDefaultTimeout(12_000);
  await page.goto("/#inventario");
  const inventory = page.locator("#inventario");
  const location = inventory.getByRole("combobox", { name: "Ubicación" });
  await location.fill("Zapopan");
  await inventory.getByRole("option", { name: /^Zapopan/ }).click();
  return { page, inventory, cards: inventory.locator(".property-grid").getByRole("article"),
    operation: inventory.getByLabel("Operación"),
    search: inventory.getByRole("button", { name: /^Buscar/ }),
    more: inventory.getByRole("button", { name: "Ver más propiedades" }) };
}

async function action(page, button, operation, offset, visible) {
  await expect(button).toBeEnabled();
  await button.evaluate(element => {
    window.catalogClickedAt = null;
    element.addEventListener("click", () => { window.catalogClickedAt = Date.now(); }, { capture: true, once: true });
  });
  const read = page.waitForResponse(response => {
    const { pathname, searchParams } = new URL(response.url());
    return pathname === "/api/properties" && searchParams.get("municipality") === "Zapopan"
      && searchParams.get("operation") === operation && searchParams.get("offset") === String(offset);
  });
  await button.click();
  const response = await read;
  expect(response.ok(), `Catálogo HTTP ${response.status()}`).toBe(true);
  await visible(await response.json());
  const clickedAt = await page.evaluate(() => window.catalogClickedAt);
  expect(typeof clickedAt).toBe("number");
  return Date.now() - clickedAt;
}

async function journey(id) {
  const { page, inventory, cards, operation, search, more } = await open();
  for (let round = -2; round < rounds; round++) {
    try {
      await operation.selectOption("sale");
      let first;
      const search_ms = await action(page, search, "sale", 0, async result => {
        expect(result.total).toBe(1000);
        expect(result.next_offset).toBe(6);
        first = result.results.map(item => item.title);
        await expect(cards.getByRole("heading")).toHaveText(first);
      });
      const pagination_ms = await action(page, more, "sale", 6, async result => {
        expect(result.next_offset).toBe(12);
        const titles = [...first, ...result.results.map(item => item.title)];
        expect(new Set(titles).size).toBe(12);
        await expect(cards.getByRole("heading")).toHaveText(titles);
      });
      await operation.selectOption("rent");
      const empty_ms = await action(page, search, "rent", 0, async result => {
        expect(result).toMatchObject({ total: 0, results: [], next_offset: null });
        await expect(inventory.getByRole("heading", { name: "Aún no hay propiedades con estos filtros." })).toBeVisible();
        await expect(cards).toHaveCount(0);
        await expect(more).toBeHidden();
      });
      if (round >= 0) samples.push({ id, round, search_ms, pagination_ms, empty_ms });
      if (round >= 0 && (round + 1) % 25 === 0) checkpoint();
    } catch (error) {
      failures.push({ id, round, error: String(error) });
      break;
    }
  }
}

try {
  await Promise.all(Array.from({ length: 10 }, (_, index) => journey(index)));
} finally {
  checkpoint();
  await browser.close();
}
if (failures.length || samples.length !== 10 * rounds) process.exitCode = 1;
