import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/main-website/lib/inventory-reading.ts", import.meta.url), "utf8");
const js = ts.transpile(source, { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 });
const { InventoryReading } = await import(`data:text/javascript;base64,${Buffer.from(js).toString("base64")}`);
const page = (ids, next_offset = null) => ({ results: ids.map((id) => ({ id })), next_offset, total: 18 });

test("retrying the third page preserves the first two", async () => {
  const received = [];
  let fail = true;
  const reading = new InventoryReading(async (_, offset) => {
    received.push(offset);
    if (offset === 12 && fail) {
      fail = false;
      throw new Error("No disponible");
    }
    return page([offset + 1], offset < 12 ? offset + 6 : null);
  });
  await reading.search("");
  await reading.more();
  await reading.more();
  assert.equal(reading.snapshot().error, "No disponible");
  await reading.retry();
  assert.deepEqual(received, [0, 6, 12, 12]);
  assert.deepEqual(reading.snapshot().result.results.map(({ id }) => id), [1, 7, 13]);
});

test("a late refresh cannot replace the results of a new search", async () => {
  let release;
  let oldReads = 0;
  const reading = new InventoryReading((query) => {
    if (query === "kind=house" && ++oldReads === 2) {
      return new Promise((resolve) => { release = resolve; });
    }
    return Promise.resolve(page([query === "kind=house" ? 1 : 2]));
  });
  await reading.search("kind=house");
  const refreshing = reading.refresh();
  await reading.search("kind=apartment");
  release(page([3]));
  await refreshing;
  assert.deepEqual(reading.snapshot().result, page([2]));
});

test("regional ordering replaces the already loaded pages and their label together", async () => {
  let release;
  const calls = [];
  const reading = new InventoryReading((query, offset) => {
    calls.push([query, offset]);
    const regional = query === "priority_region=guadalajara";
    if (regional && offset === 6) return new Promise((resolve) => { release = resolve; });
    return Promise.resolve(page([offset + (regional ? 40 : 1)], offset + 6));
  });
  await reading.search("");
  await reading.more();
  const replacing = reading.search("", "guadalajara");
  await Promise.resolve();
  assert.equal(reading.snapshot().appliedRegion, null);
  assert.deepEqual(reading.snapshot().result, page([1, 7], 12));
  release(page([46], 12));
  await replacing;
  assert.equal(reading.snapshot().appliedRegion, "guadalajara");
  assert.deepEqual(reading.snapshot().result, page([40, 46], 12));
  await reading.search("municipality=Merida", "guadalajara");
  assert.equal(reading.snapshot().appliedRegion, null);
  assert.deepEqual(calls.at(-1), ["municipality=Merida", 0]);
});
