import assert from "node:assert/strict";
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { test, after } from "node:test";
import ts from "typescript";
const temp = mkdtempSync(join(tmpdir(), "maia-capture-journey-"));
for (const [source, name] of [
  ["src/main-website/lib/owner-draft.ts", "owner-draft.js"],
  ["src/main-website/lib/owner-capture-journey.ts", "owner-capture-journey.js"],
  ["src/crm/lib/capture-review-session.ts", "capture-review-session.js"],
])
  writeFileSync(
    join(temp, name),
    ts.transpileModule(readFileSync(source, "utf8"), {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
      },
    }).outputText,
  );
const require = createRequire(import.meta.url);
const { OwnerCaptureJourney } = require(join(temp, "owner-capture-journey.js"));
const { CaptureReviewSession } = require(
  join(temp, "capture-review-session.js"),
);
after(() => rmSync(temp, { recursive: true, force: true }));
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
};
const row = (id = "a", revision = 1, status = "draft") => ({
  id,
  revision,
  status,
  data: { title: id },
  assets: [],
});
const owner = { email: "owner@example.com", verified: true };
function journeyHarness(request = async () => {}) {
  const changes = [],
    drafts = [],
    rows = [],
    feedback = [],
    accounts = [];
  const journey = new OwnerCaptureJourney({
    request,
    session: async () => {},
    changed: (value) => changes.push(value),
    draftChanged: (capture, data) => drafts.push({ capture, data }),
    rows: (value) => rows.push(value),
    feedback: (value) => feedback.push(value),
    needsAccount: () => accounts.push(true),
    blocked: () => false,
  });
  return { journey, changes, drafts, rows, feedback, accounts };
}
const context = (
  account = owner,
  capture = null,
  data = { title: "latest" },
  draftId = "a",
) => ({ owner: account, capture, data, draftId });

test("submit uses the saved revision and ignores a response for a previous draft", async () => {
  const account = { ...owner, phone: "3312345678", phone_verified: true };
  const sent = deferred();
  const requests = [];
  const h = journeyHarness(async (path, init) => {
    requests.push([path, init?.body && JSON.parse(init.body)]);
    if (path === "/capture/account") return { account };
    if (path === "/capture/requests") return row("a", 2);
    return sent.promise;
  });
  h.journey.update(context(account, row("a", 1)));
  const result = h.journey.run(() => h.journey.submit(() => {}, () => assert.fail()));
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(requests[2], ["/capture/requests/a", { action: "submit", revision: 2 }]);
  h.journey.update(context(account, row("b", 1), {}, "b"));
  sent.resolve(row("a", 3, "submitted"));
  await result;
  assert.deepEqual(h.changes.map((value) => value.id), ["a"]);
  assert.equal(h.feedback.some(({ notice }) => notice?.includes("Recibimos")), false);
});
test("registration and verification resume the current draft once with fresh data and revision", async () => {
  const writes = [];
  const h = journeyHarness(async (_path, init) => {
    writes.push(JSON.parse(init.body));
    return row("a", 8);
  });
  h.journey.update(context(null, null, { title: "before registration" }));
  h.journey.requireAccount(async () => {
    await h.journey.persist();
  });
  assert.equal(h.accounts.length, 1);
  h.journey.update(context({ ...owner, verified: false }));
  await h.journey.resumePending();
  assert.equal(writes.length, 0);
  h.journey.update(
    context(owner, row("a", 7), { title: "after verification" }),
  );
  await h.journey.resumePending();
  await h.journey.resumePending();
  assert.deepEqual(writes, [
    { id: "a", revision: 7, data: { title: "after verification" } },
  ]);
  assert.equal(h.changes[0].revision, 8);
});
test("changing account or draft discards deferred anonymous work", async () => {
  for (const change of ["account", "draft"]) {
    const h = journeyHarness();
    let executed = 0;
    h.journey.update(context(null));
    h.journey.requireAccount(async () => {
      executed++;
    });
    h.journey.update(context({ ...owner, verified: false }));
    h.journey.update(
      change === "account"
        ? context({ ...owner, email: "other@example.com" })
        : context(owner, null, {}, "b"),
    );
    await h.journey.resumePending();
    assert.equal(executed, 0);
  }
});
test("a late persisted draft cannot replace another account's current capture", async () => {
  const response = deferred();
  const h = journeyHarness(() => response.promise);
  h.journey.update(context(owner, row()));
  const saving = h.journey.persist();
  h.journey.update(
    context({ ...owner, email: "other@example.com" }, row("b"), {}, "b"),
  );
  response.resolve(row("a", 2));
  await assert.rejects(saving, /cuenta o la solicitud cambió/);
  assert.equal(h.changes.length, 0);
});
test("a retired upload session cannot apply files or make another request under a new owner", async () => {
  const response = deferred();
  const h = journeyHarness(async () => row());
  h.journey.update(context(owner, row()));
  let requests = 0;
  const upload = h.journey.assetSession(() => { requests++; return response.promise; });
  const sent = upload.upload("a", {}, () => {});
  h.journey.update(context({ ...owner, email: "other@example.com" }, row()));
  response.resolve(row("a", 2));
  upload.changed(await sent);
  await assert.rejects(upload.upload("a", {}, () => {}), /cuenta o la solicitud cambió/);
  assert.equal(requests, 1);
  assert.deepEqual(h.drafts, []);
});
test("video completion adopts a skipped revision and merges independent edits", async () => {
  const pending = { ...row("a", 4), video: { attempt_id: "b", state: "pending" } };
  const ready = {
    ...row("a", 6), data: { ...pending.data, price: "500000", videos: [] },
    video: { attempt_id: "b", state: "ready", url: "/api/capture/videos/b" },
  };
  const h = journeyHarness(async () => ready);
  h.journey.update(context(owner, pending, { title: "Mi edición" }));
  await h.journey.refreshVideo();
  assert.deepEqual(h.drafts[0], { capture: ready, data: { title: "Mi edición", price: "500000", videos: [] } });
});
test("a concurrent edit to the same field keeps the old write revision and reveals the finished video", async () => {
  const pending = { ...row("a", 4), video: { attempt_id: "b", state: "pending" } };
  const ready = { ...row("a", 6), data: { title: "Otra pestaña", videos: [] }, video: { state: "ready" } };
  const h = journeyHarness(async () => ready);
  h.journey.update(context(owner, pending, { title: "Mi edición" }));
  await h.journey.refreshVideo();
  assert.equal(h.drafts[0].capture.revision, 4);
  assert.equal(h.drafts[0].capture.video.state, "ready");
  assert.equal(h.drafts[0].data.title, "Mi edición");
  assert.match(h.feedback[0].error.message, /otra pestaña/);
});
test("saving retries once when the worker publishes the video between the read and write", async () => {
  const pending = { ...row("a", 4), video: { attempt_id: "b", state: "pending" } };
  const ready = { ...row("a", 5), data: { title: "a", videos: [] }, video: { state: "ready" } };
  let reads = 0;
  const writes = [];
  const h = journeyHarness(async (_path, init) => {
    if (!init) return ++reads === 1 ? pending : ready;
    writes.push(JSON.parse(init.body));
    if (writes.length === 1) throw Object.assign(new Error("stale"), { status: 422 });
    return row("a", 6);
  });
  h.journey.update(context(owner, pending, { title: "Mi edición" }));
  await h.journey.persist();
  assert.deepEqual(writes.map(({ revision }) => revision), [4, 5]);
  assert.equal(writes[1].data.title, "Mi edición");
});
test("list reads survive draft navigation but never cross account changes", async () => {
  for (const accountChanged of [false, true]) {
    const response = deferred();
    const h = journeyHarness(() => response.promise);
    h.journey.update(context());
    const reading = h.journey.loadRows();
    h.journey.update(
      context(
        accountChanged ? { ...owner, email: "other@example.com" } : owner,
        row("b"),
        {},
        "b",
      ),
    );
    response.resolve({ captures: [row()] });
    await reading;
    assert.equal(h.rows.length, accountChanged ? 0 : 1);
  }
});
test("a late mail deep link cannot reopen a draft after navigation", async () => {
  const response = deferred();
  const h = journeyHarness(() => response.promise);
  h.journey.update(context());
  const opening = h.journey.openRequested("a");
  h.journey.cancelOpen();
  response.resolve(row());
  assert.equal(await opening, null);
});
test("bootstrap authorizes a cached draft and ignores an older disposed mount", async () => {
  let authorize = 0;
  const h = journeyHarness(async (path) => {
    if (path === "/capture/catalog") return {};
    if (path === "/capture/account") return { account: owner };
    authorize++;
    return row("a", 4);
  });
  const saved = JSON.stringify({
    id: "a",
    ownerEmail: owner.email,
    data: { title: "local" },
    capture: row("a", 3),
  });
  const result = await h.journey.bootstrap(saved);
  assert.equal(authorize, 1);
  assert.equal(result.draft.data.title, "local");
  const stale = h.journey.bootstrap(saved);
  h.journey.stop();
  h.journey.resume();
  assert.equal(await stale, null);
});
test("the owner operation gate suppresses simultaneous submissions and releases after failure", async () => {
  const h = journeyHarness();
  const pause = deferred();
  let calls = 0;
  h.journey.update(context());
  const first = h.journey.run(async () => {
    calls++;
    await pause.promise;
  });
  await h.journey.run(async () => {
    calls++;
  });
  pause.resolve();
  await first;
  await h.journey.run(async () => {
    calls++;
    throw new Error("failure");
  });
  assert.equal(calls, 2);
  assert.equal(h.feedback.at(-1).busy, false);
  assert.ok(h.feedback.some((value) => value.error?.message === "failure"));
});
test("CRM keeps a confirmed approval when its subsequent list read fails", async () => {
  let writes = 0;
  const review = new CaptureReviewSession({
    request: async (_path, init) => {
      if (init?.method === "POST") {
        writes++;
        return row("a", 2, "approved");
      }
      throw new Error("offline");
    },
    now: () => "12:00",
  });
  review.select(row("a", 1, "submitted"));
  await review.act("approve");
  assert.equal(writes, 1);
  assert.equal(review.snapshot().selected.status, "approved");
  assert.equal(review.snapshot().rows[0].revision, 2);
  assert.equal(review.snapshot().error, null);
  assert.match(
    review.snapshot().notice,
    /Revisión aprobada.*lista no pudo actualizarse/,
  );
  assert.equal(review.snapshot().busy, false);
});
test("CRM cannot replace a newly selected request with an older write response", async () => {
  const response = deferred();
  const review = new CaptureReviewSession({
    request: async (_path, init) =>
      init?.method === "POST"
        ? response.promise
        : { captures: [row("a", 2), row("b")] },
    now: () => "12:00",
  });
  review.select(row());
  const writing = review.act("approve");
  review.select(row("b"));
  response.resolve(row("a", 2, "approved"));
  await writing;
  assert.equal(review.snapshot().selected.id, "b");
  assert.equal(review.snapshot().notice, "");
});
test("CRM serializes writes and preserves structured rejection for the caller", async () => {
  const response = deferred();
  let writes = 0;
  const failure = Object.assign(new Error("outside zone"), {
    issues: [
      {
        field: "outside_area_approved",
        code: "outside_area_approval_required",
      },
    ],
  });
  const review = new CaptureReviewSession({
    request: async () => {
      writes++;
      return response.promise;
    },
    now: () => "12:00",
  });
  review.select(row());
  const first = review.act("approve");
  await review.act("approve");
  response.reject(failure);
  await first;
  assert.equal(writes, 1);
  assert.equal(review.snapshot().error, failure);
  assert.equal(review.snapshot().selected.revision, 1);
});
test("CRM ignores an old selection's refresh", async () => {
  const response = deferred();
  const review = new CaptureReviewSession({
    request: async (path) =>
      path === "/crm/captures" ? { captures: [row()] } : response.promise,
    now: () => "12:00",
  });
  review.select(row());
  const refreshing = review.refresh();
  await Promise.resolve();
  await Promise.resolve();
  review.select(row("b"));
  response.resolve(row("a", 2));
  await refreshing;
  assert.equal(review.snapshot().selected.id, "b");
});

test("CRM list reconciliation cannot downgrade a confirmed revision", async () => {
  const review = new CaptureReviewSession({
    request: async (_path, init) => init?.method === "POST" ? row("a", 5, "published") : { captures: [row("a", 4, "accepted")] },
    now: () => "12:00",
  });
  review.select(row("a", 4, "accepted"));
  await review.act("publish");
  assert.equal(review.snapshot().selected.status, "published");
  assert.equal(review.snapshot().rows[0].status, "published");
  assert.equal(review.snapshot().rows[0].revision, 5);
});

test("persist rejects unverified owners without sending a write", async () => {
  let requests = 0;
  const h = journeyHarness(async () => { requests++; });
  h.journey.update(context({ ...owner, verified: false }));
  await assert.rejects(h.journey.persist(), /Verifica tu email/);
  assert.equal(requests, 0);
});

test("CRM background sync adopts acceptance in both list and selected detail", async () => {
  const review = new CaptureReviewSession({ request: async () => ({ captures: [row("a", 3, "accepted")] }), now: () => "12:00" });
  review.select(row("a", 2, "approved"));
  await review.sync();
  assert.equal(review.snapshot().selected.status, "accepted");
  assert.equal(review.snapshot().rows[0].status, "accepted");
  assert.equal(review.snapshot().busy, false);
  assert.equal(review.snapshot().notice, "");
});
test("CRM background sync cannot replace a different selected request", async () => {
  const pending = deferred();
  const review = new CaptureReviewSession({ request: () => pending.promise, now: () => "12:00" });
  review.select(row("a", 2, "approved"));
  const syncing = review.sync();
  review.select(row("b", 1, "submitted"));
  pending.resolve({ captures: [row("a", 3, "accepted")] });
  await syncing;
  assert.equal(review.snapshot().selected.id, "b");
});
test("owner background status updates publication but never overwrites a draft", async () => {
  let reads = 0;
  const h = journeyHarness(async () => { reads++; return row("a", 4, "published"); });
  h.journey.update(context(owner, row("a", 3, "accepted"), {}, "a"));
  await h.journey.syncStatus();
  assert.equal(h.changes[0].status, "published");
  h.journey.update(context(owner, row("a", 3, "draft"), {title:"unsaved"}, "a"));
  assert.equal(await h.journey.syncStatus(), null);
  assert.equal(reads, 1);
});
test("owner background status cannot cross an account change", async () => {
  const pending = deferred();
  const h = journeyHarness(() => pending.promise);
  h.journey.update(context(owner, row("a", 3, "accepted"), {}, "a"));
  const syncing = h.journey.syncStatus();
  h.journey.update(context({...owner,email:"other@example.test"}, null));
  pending.resolve(row("a", 4, "published"));
  assert.equal(await syncing, null);
  assert.equal(h.changes.length, 0);
});
test("owner background reads started before an action cannot overwrite its result", async () => {
  const pending = deferred();
  const h = journeyHarness(() => pending.promise);
  h.journey.update(context(owner, row("a", 3, "approved"), {}, "a"));
  const syncing = h.journey.syncStatus();
  await h.journey.run(async () => {});
  pending.resolve(row("a", 3, "approved"));
  assert.equal(await syncing, null);
  assert.equal(h.changes.length, 0);
});
