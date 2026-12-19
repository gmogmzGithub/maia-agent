import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse } from "@playwright/test";
import { compose, django, sql } from "./lab";

async function read(response: APIResponse) {
  expect(response.ok(), `HTTP ${response.status()} ${response.url()} ${await response.text()}`).toBeTruthy();
  return response.json();
}

type Audit = {
  drafts: string[];
  receipts: { id: string; to: string; attempt: string }[];
};

function provider(control: "" | "/release-draft" | "/release-receipt" = ""): Audit {
  const url = JSON.stringify(`http://127.0.0.1:8080/audit/followup${control}`);
  const request = control ? `Request(${url}, data=b'{}')` : url;
  return JSON.parse(compose("exec", "-T", "model", "python", "-c",
    `from urllib.request import Request, urlopen; print(urlopen(${request}, timeout=5).read().decode())`));
}

for (const optOutFirst of [true, false]) {
  test(`B1 conserva la baja con ${optOutFirst ? "el borrador en preparación" : "la aceptación previa del proveedor"}`, async ({
    browser, baseURL,
  }) => {
    test.setTimeout(90_000);
    const guest = await browser.newContext({ baseURL });
    const staff = await browser.newContext({ baseURL });
    const control = optOutFirst ? "/release-draft" : "/release-receipt";
    try {
      const guestHeaders = { "X-CSRFToken": (await read(await guest.request.get("/api/session"))).csrf_token };
      const conversation = await read(await guest.request.post("/api/conversations", { headers: guestHeaders, data: {} }));
      const channel = `/api/conversations/${conversation.id}`;
      const prospectId = Number(django("from followup_seed import prepare; "
        + `print(prepare(${JSON.stringify(conversation.id)}, ${optOutFirst ? "True" : "False"}))`));
      expect(prospectId).toBeGreaterThan(0);
      const staffCsrf = await read(await staff.request.get("/api/session"));
      await read(await staff.request.post("/api/auth/login", {
        headers: { "X-CSRFToken": staffCsrf.csrf_token },
        data: { email: "admin@maia-e2e.invalid", password: "only-for-maia-e2e" },
      }));
      const crm = await staff.newPage();
      await crm.goto("/crm");
      await crm.getByRole("button", { name: "Prospectos", exact: true }).click();
      const name = optOutFirst ? "Prospecto B1 baja primero" : "Prospecto B1 aceptación primero";
      await crm.getByRole("button", { name: new RegExp(name) }).click();
      await expect(crm.getByRole("heading", { name: "Seguimiento por WhatsApp" })).toBeVisible();

      const permission = await read(await guest.request.put(`${channel}/followup-permission`, {
        headers: guestHeaders, data: { allowed: true },
      }));
      expect(permission.followup_permission).toBe(true);
      const followup = `/api/crm/prospects/${prospectId}/followup`;
      const readFollowup = async () => read(await staff.request.get(followup));
      const initial = await readFollowup();
      expect(initial).toMatchObject({ cycle: { permission: true }, opted_out: false });

      django("from datalayer.followups import maintain; maintain()");
      const recipient = optOutFirst ? "523312345695" : "523312345696";
      const receipts = () => provider().receipts.filter(item => item.to === recipient);
      if (optOutFirst) {
        await expect.poll(() => provider().drafts, { timeout: 20_000 }).toContain("baja_primero");
        expect(receipts()).toEqual([]);
      } else {
        await expect.poll(receipts, { timeout: 20_000 }).toHaveLength(1);
      }
      const inProgress = (await readFollowup()).attempts.find((attempt: { day: number }) => attempt.day === 5);
      expect(inProgress).toMatchObject(optOutFirst ? { status: "preparing" } : { delivery_status: "sending" });

      const stop = crm.waitForResponse(response => response.url().endsWith(followup)
        && response.request().method() === "POST");
      await crm.getByRole("button", { name: "Dar de baja el seguimiento" }).click();
      expect((await stop).status()).toBe(200);
      await expect(crm.getByText(/Permiso: No desea mensajes/)).toBeVisible();
      provider(control);
      const outcome = optOutFirst ? "skipped" : "sent";
      await expect.poll(async () => (await readFollowup()).attempts, { timeout: 15_000 })
        .toContainEqual(expect.objectContaining({ id: inProgress.id, status: outcome }));
      const accepted = receipts();
      expect(accepted).toHaveLength(optOutFirst ? 0 : 1);

      compose("restart", "worker");
      const id = Number(inProgress.id);
      expect(Number.isSafeInteger(id)).toBe(true);
      django("from datalayer.followups import maintain; from worker.dispatch import enqueue_followup; "
        + `maintain(); maintain(); enqueue_followup(${id})`);
      await expect.poll(() => sql(
        "SELECT status FROM procrastinate_jobs WHERE task_name='process_followup' "
        + `AND args->>'attempt_id'='${id}' ORDER BY id DESC LIMIT 1`,
      ), { timeout: 15_000 }).toBe("succeeded");

      const next = await read(await guest.request.post(`${channel}/messages`, {
        headers: guestHeaders,
        data: { text: "Consulta posterior a la reanudación. Busco otra casa.", client_message_id: randomUUID() },
      }));
      expect(next.followup_permission).toBe(false);
      await expect.poll(async () => (await read(await guest.request.get(channel))).processing, {
        timeout: 15_000,
      }).toBe(false);
      const persisted = await readFollowup();
      expect(persisted).toMatchObject({
        cycle: { id: initial.cycle.id, permission: false, reason: "opted_out" }, opted_out: true,
      });
      expect(persisted.attempts.filter((attempt: { day: number }) => attempt.day >= 5))
        .toEqual([expect.objectContaining({ id, status: outcome })]);
      expect(receipts()).toEqual(accepted);
    } finally {
      provider(control);
      await Promise.all([guest.close(), staff.close()]);
    }
  });
}
