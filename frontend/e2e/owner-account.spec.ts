import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { django, sql } from "./lab";

function recordedMail(recipient: string, action: "verify" | "reset") {
  const project = process.env.MAIA_E2E_PROJECT;
  if (!project?.startsWith("maia-browser-test-")) throw new Error("Ejecuta el lanzador del laboratorio");
  const inspectMail = `
from email import policy
from email.parser import BytesParser
from pathlib import Path
import sys

recipient, action = sys.argv[1:]
for path in sorted(Path('/app/private-mail').glob('*.log'), reverse=True):
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    if str(message['To']) != recipient:
        continue
    body = message.get_body(preferencelist=('plain',))
    for line in body.get_content().splitlines() if body else ():
        if line.startswith('http://127.0.0.1:13000/propietarios#' + action + '='):
            print(line)
            sys.exit()
`;
  return execFileSync("docker", [
    "compose", "--env-file", "/dev/null", "-f", "compose.e2e.yaml", "-p", project,
    "exec", "-T", "worker", "python", "-c", inspectMail, recipient, action,
  ], { cwd: "..", encoding: "utf8", timeout: 10_000 }).trim();
}

async function openMailLink(page: Page, email: string, action: "verify" | "reset") {
  let link = "";
  await expect.poll(() => {
    link = recordedMail(email, action);
    return Boolean(link);
  }, { timeout: 15_000, message: `El worker debe archivar el correo de ${action}` }).toBe(true);
  await page.goto(link);
}

async function signIn(page: Page, email: string, password: string) {
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
}

test("la cuenta propietaria se verifica y recupera el acceso desde otra sesión", async ({ browser, baseURL }) => {
  const registration = await browser.newContext({ baseURL });
  const recovery = await browser.newContext({ baseURL });
  try {
    for (const context of [registration, recovery]) {
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const email = `recovery-${randomUUID()}@maia-e2e.invalid`;
    const oldPassword = "Synthetic-Owner-Password-41!";
    const newPassword = "Synthetic-Owner-Password-82!";
    const signup = await registration.newPage();
    await signup.goto("/propietarios");
    await signup.getByRole("button", { name: "Crear cuenta", exact: true }).click();
    await signup.getByLabel("Email", { exact: true }).fill(email);
    await signup.getByLabel("Teléfono", { exact: true }).fill("+523312345699");
    await signup.getByLabel("Contraseña", { exact: true }).fill(oldPassword);
    await signup.getByRole("button", { name: "Crear cuenta y continuar" }).click();
    await expect(signup.getByRole("heading", { name: "Verifica tu correo para continuar" })).toBeVisible();

    const visitor = await recovery.newPage();
    await openMailLink(visitor, email, "verify");
    await expect(visitor.getByText(/Inicia sesión con la cuenta del enlace/)).toBeVisible();
    const unverified = await signup.request.get("/api/capture/account");
    expect((await unverified.json()).account.verified).toBe(false);

    const signedIn = await registration.newPage();
    await openMailLink(signedIn, email, "verify");
    await expect(signedIn.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();

    await visitor.getByRole("button", { name: "Olvidé mi contraseña" }).click();
    await visitor.getByLabel("Email", { exact: true }).fill(email);
    await visitor.getByRole("button", { name: "Enviar enlace" }).click();
    await expect(visitor.getByText(/Si existe una cuenta con ese email/)).toBeVisible();

    const datedLink = (seconds: string) => django(`
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from datalayer.models import User
account = User.objects.get(email=${JSON.stringify(email)})
generator = PasswordResetTokenGenerator()
issued_at = generator._now() - timedelta(seconds=${seconds})
generator._now = lambda: issued_at
print(f'/propietarios#reset={urlsafe_base64_encode(force_bytes(account.pk))}:{generator.make_token(account)}')
`);
    const earlierLink = datedLink("5");
    const expired = await recovery.newPage();
    await expired.goto(datedLink("settings.PASSWORD_RESET_TIMEOUT + 1"));
    await expired.getByLabel("Contraseña", { exact: true }).fill(newPassword);
    await expired.getByRole("button", { name: "Cambiar contraseña" }).click();
    await expect(expired.getByRole("dialog").getByText("Enlace inválido", { exact: true })).toBeVisible();

    const reset = await recovery.newPage();
    await openMailLink(reset, email, "reset");
    await reset.getByLabel("Contraseña", { exact: true }).fill(newPassword);
    await reset.getByRole("button", { name: "Cambiar contraseña" }).click();
    await expect(reset.getByText(/Contraseña actualizada/)).toBeVisible();
    const previousSession = await signedIn.request.get("/api/capture/account");
    expect(previousSession.ok()).toBeTruthy();
    expect((await previousSession.json()).account).toBeNull();

    const replay = await recovery.newPage();
    await openMailLink(replay, email, "reset");
    await replay.getByLabel("Contraseña", { exact: true }).fill(oldPassword);
    await replay.getByRole("button", { name: "Cambiar contraseña" }).click();
    await expect(replay.getByRole("dialog").getByText("Enlace inválido", { exact: true })).toBeVisible();

    const earlier = await recovery.newPage();
    await earlier.goto(earlierLink);
    await earlier.getByLabel("Contraseña", { exact: true }).fill(oldPassword);
    await earlier.getByRole("button", { name: "Cambiar contraseña" }).click();
    await expect(earlier.getByRole("dialog").getByText("Enlace inválido", { exact: true })).toBeVisible();

    await signIn(reset, email, oldPassword);
    const loginError = reset.getByRole("dialog");
    await expect(loginError.getByText(/Email o contraseña incorrectos/)).toBeVisible();
    await loginError.getByRole("button", { name: "Entendido" }).click();
    await signIn(reset, email, newPassword);
    await expect(reset.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
  } finally {
    await Promise.all([registration.close(), recovery.close()]);
  }
});

test("D2 respeta los límites del código y conserva el borrador al cambiar celular y contraseña", async ({ browser, baseURL }) => {
  test.setTimeout(65_000);
  const first = await browser.newContext({ baseURL });
  const second = await browser.newContext({ baseURL });
  const recovery = await browser.newContext({ baseURL });
  try {
    for (const context of [first, second, recovery]) {
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const email = "owner-phone-d2@maia-e2e.invalid";
    const oldPassword = "Synthetic-Owner-Password-41!";
    const newPassword = "Synthetic-Owner-Password-82!";
    const phone = "+523312349601";
    const alternate = "+523312349602";
    django("from django.utils import timezone; from datalayer.models import User; "
      + `User.objects.create_user('${email}', '${oldPassword}', phone='+523312349600', email_verified_at=timezone.now())`);
    const edit = await first.newPage();
    const oldSession = await second.newPage();
    for (const page of [edit, oldSession]) {
      await page.goto("/propietarios");
      await page.getByRole("button", { name: "Iniciar sesión", exact: true }).click();
      await signIn(page, email, oldPassword);
      await expect(page.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
    }

    const id = randomUUID();
    const account = await (await edit.request.get("/api/session")).json();
    const saved = await edit.request.post("/api/capture/requests", {
      headers: { "X-CSRFToken": account.csrf_token },
      data: { id, revision: 0, data: { title: "Borrador D2", description: "Datos privados persistidos" } },
    });
    expect(saved.ok(), await saved.text()).toBe(true);
    async function start(page: Page, number: string) {
      const change = page.getByRole("button", { name: "Cambiar número", exact: true });
      await change.click();
      await page.getByLabel("Nuevo celular").fill(number);
      await page.getByLabel("Confirma tu contraseña").fill(oldPassword);
      return requestCode(page, "Generar código de prueba");
    }
    async function requestCode(page: Page, label: string) {
      const received = page.waitForResponse(response => response.url().endsWith("/api/phone-verification")
        && response.request().method() === "POST" && response.request().postDataJSON().action === "start");
      await page.getByRole("button", { name: label, exact: true }).click();
      const response = await received;
      expect(response.ok(), await response.text()).toBe(true);
      return response.json();
    }
    const challenge = await start(edit, phone);
    const openInOtherSession = await start(oldSession, alternate);
    const setClock = (at: number) => edit.evaluate(value => { Date.now = () => value; }, at);
    const resend = Date.parse(challenge.resend_at);
    const expiry = Date.parse(challenge.expires_at);
    await setClock(resend - 1);
    await expect(edit.getByRole("button", { name: "Solicitar otro en 1 s" })).toBeDisabled();
    await setClock(resend);
    const resendButton = edit.getByRole("button", { name: "Solicitar otro código" });
    await expect(resendButton).toBeEnabled();
    await edit.getByLabel("Código de seis dígitos").fill(challenge.development_code);
    await setClock(expiry - 1);
    const confirm = edit.getByRole("button", { name: "Verificar celular", exact: true });
    await expect(confirm).toBeEnabled();
    await setClock(expiry);
    await expect(edit.getByText("El código venció. Solicita otro.")).toBeVisible();
    await expect(confirm).toBeDisabled();
    sql(`UPDATE core_phoneverification SET created_at = now() - interval '60 seconds'
      WHERE id = '${challenge.id}'`);
    const fresh = await requestCode(edit, "Solicitar otro código");
    const csrf = (await (await oldSession.request.get("/api/session")).json()).csrf_token;
    const crossSession = await oldSession.request.post("/api/phone-verification", {
      headers: { "X-CSRFToken": csrf },
      data: { action: "confirm", purpose: "owner", id: fresh.id, code: fresh.development_code },
    });
    expect(crossSession.status()).toBe(422);
    expect((await crossSession.json()).detail).toBe("Solicita un código desde esta sesión.");
    await setClock(Date.parse(fresh.expires_at) - 1000);
    await edit.getByLabel("Código de seis dígitos").fill(fresh.development_code);
    await confirm.click();
    await expect(edit.getByText(new RegExp(`${phone.slice(1)}, verificación simulada`))).toBeVisible();

    await oldSession.getByLabel("Código de seis dígitos").fill(openInOtherSession.development_code);
    await oldSession.getByRole("button", { name: "Verificar celular", exact: true }).click();
    await expect(oldSession.getByRole("dialog").getByText("Solicita un código desde esta sesión.", { exact: true })).toBeVisible();
    const requestReset = await recovery.newPage();
    await requestReset.goto("/propietarios");
    await requestReset.getByRole("button", { name: "Iniciar sesión", exact: true }).click();
    await requestReset.getByRole("button", { name: "Olvidé mi contraseña" }).click();
    await requestReset.getByLabel("Email", { exact: true }).fill(email);
    await requestReset.getByRole("button", { name: "Enviar enlace" }).click();
    const reset = await recovery.newPage();
    await openMailLink(reset, email, "reset");
    await reset.getByLabel("Contraseña", { exact: true }).fill(newPassword);
    await reset.getByRole("button", { name: "Cambiar contraseña" }).click();
    await expect(reset.getByText(/Contraseña actualizada/)).toBeVisible();
    expect((await oldSession.request.get(`/api/capture/requests/${id}`)).status()).toBe(401);
    await signIn(reset, email, newPassword);
    await expect(reset.getByRole("button", { name: /Borrador D2/ })).toBeVisible();
    const draft = await (await reset.request.get(`/api/capture/requests/${id}`)).json();
    expect(draft.data.description).toBe("Datos privados persistidos");
    expect((await (await reset.request.get("/api/capture/account")).json()).account.phone).toBe(phone);

    await reset.getByRole("button", { name: /Borrador D2/ }).click();
    const workspace = reset.getByRole("button", { name: /Mis propiedades/ });
    await expect(workspace).toBeVisible();
    sql("UPDATE core_user SET is_active = false WHERE email = 'owner-phone-d2@maia-e2e.invalid'");
    await reset.evaluate(() => window.dispatchEvent(new Event("focus")));
    expect((await reset.request.get(`/api/capture/requests/${id}`)).status()).toBe(401);
    await expect(workspace).toBeHidden();
  } finally {
    await Promise.all([first.close(), second.close(), recovery.close()]);
  }
});
