import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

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
