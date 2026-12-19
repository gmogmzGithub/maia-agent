import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { compose, composeArguments, django } from "./lab";

const families = [
  { kind: "Casa", operation: "Preventa", subtype: "Casa de ciudad", rooms: "3" },
  { kind: "Local Comercial", operation: "Renta", subtype: "", rooms: "0" },
  { kind: "Nave industrial", operation: "Venta", subtype: "", rooms: "0" },
  { kind: "Rancho", operation: "Venta", subtype: "", rooms: "1" },
];

test.beforeEach(() => {
  // Independent journeys share the proxy IP. Age only its owner login window.
  django("from datetime import timedelta; from hashlib import sha256; from socket import gethostbyname; "
    + "from django.utils import timezone; from datalayer.models import AccountThrottle; "
    + "AccountThrottle.objects.filter(key=sha256(('login:'+gethostbyname('web')).encode()).hexdigest())"
    + ".update(started_at=timezone.now()-timedelta(minutes=16))");
});

async function enter(page: Page, email: string) {
  await page.goto("/propietarios");
  await page.getByRole("button", { name: "Iniciar sesión", exact: true }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill("only-for-maia-e2e");
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
}

function continueButton(page: Page) {
  return page.getByRole("button", { name: /^Continuar/ });
}

function confirmLocation(page: Page) {
  return page.getByRole("button", { name: /^Confirmar ubicación y continuar/ });
}

function photoCount(page: Page, count: number) {
  return page.getByText(`${count} fotos guardadas`, { exact: true });
}

async function photoFiles(page: Page, first: number, count: number) {
  const pngs = await page.evaluate(({ first, count }) => {
    const canvas = document.createElement("canvas");
    canvas.width = 800;
    canvas.height = 600;
    const drawing = canvas.getContext("2d")!;
    return Array.from({ length: count }, (_, index) => {
      drawing.fillStyle = `hsl(${(first + index) * 40}, 65%, 45%)`;
      drawing.fillRect(0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/png").split(",")[1];
    });
  }, { first, count });
  return pngs.map((png, index) => ({
    name: `foto-${first + index}.png`, mimeType: "image/png", buffer: Buffer.from(png, "base64"),
  }));
}

async function selectPhotos(page: Page, first: number, count: number,
  extra: { name: string; mimeType: string; buffer: Buffer }[] = []) {
  const photos = await photoFiles(page, first, count);
  await page.getByLabel("Seleccionar archivos de fotos").setInputFiles([...photos, ...extra]);
}

async function addPhotos(page: Page, first: number, count: number) {
  await selectPhotos(page, first, count);
  await expect(photoCount(page, first + count - 1)).toBeVisible({ timeout: 15_000 });
}

async function tabTo(page: Page, control: Locator, tabKey: string) {
  await expect(control).toBeVisible();
  await expect(control).toBeEnabled();
  for (let attempt = 0; attempt < 60; attempt++) {
    if (await control.evaluate(element => element === document.activeElement)) return;
    await page.keyboard.press(tabKey);
  }
  await expect(control, `El control debe poder alcanzarse con ${tabKey}`).toBeFocused();
}

test("R03-07 permite corregir ubicación y fotos y retomar el borrador con teclado", async ({ browser, browserName, baseURL }) => {
  const context = await browser.newContext({ baseURL });
  try {
    await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
      ? route.continue() : route.abort());
    const page = await context.newPage();
    await enter(page, "owner@maia-e2e.invalid");
    const session = await (await page.request.get("/api/session")).json();
    const id = randomUUID();
    const title = `Casa con teclado ${id.slice(0, 8)}`;
    const draft = await page.request.post("/api/capture/requests", {
      headers: { "X-CSRFToken": session.csrf_token },
      data: { id, revision: 0, data: {
        kind: "house", title, price: "250000", private_address: "Calle de prueba 42",
        state: "Jalisco", municipality: "Zapopan", neighborhood: "Centro",
      } },
    });
    expect(draft.ok(), await draft.text()).toBe(true);
    await page.reload();

    // WebKit on macOS uses Option+Tab to include buttons in the focus traversal.
    const tabKey = browserName === "webkit" && process.platform === "darwin" ? "Alt+Tab" : "Tab";
    async function activate(control: Locator) {
      await tabTo(page, control, tabKey);
      await page.keyboard.press("Enter");
    }

    const row = page.getByRole("button", { name: new RegExp(title) });
    const description = page.getByRole("textbox", { name: /^Descripción/ });
    const text = "Descripcion conservada tras corregir la carga";
    const dialog = page.getByRole("dialog", { name: "No pudimos continuar" });
    await activate(row);
    await activate(continueButton(page));
    await expect(page.getByText(/Puedes completar la dirección manualmente/).first()).toBeVisible();
    const municipality = page.getByRole("textbox", { name: "Municipio", exact: true });
    await tabTo(page, municipality, tabKey);
    await page.keyboard.press("ControlOrMeta+A");
    await page.keyboard.press("Backspace");
    await activate(confirmLocation(page));
    await expect(dialog).toContainText("Municipio");
    await expect(dialog.getByRole("button", { name: "Ir al campo" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(municipality).toBeFocused();
    await expect(municipality).toHaveAttribute("aria-invalid", "true");
    await expect(municipality).toHaveAccessibleDescription(/Completa este campo para continuar/);
    await page.keyboard.type("Zapopan");
    await expect(municipality).not.toHaveAttribute("aria-invalid", "true");
    await activate(confirmLocation(page));
    await tabTo(page, description, tabKey);
    await page.keyboard.type(text);
    await page.getByRole("button", { name: "Sugerir con Maia" }).click();
    const suggestion = page.getByRole("region", { name: "Sugerencia de Maia" });
    await expect(suggestion).toContainText(text);
    await expect(description).toHaveValue(text);
    await suggestion.getByRole("button", { name: "Descartar" }).click();
    await expect(description).toHaveValue(text);
    await activate(continueButton(page));

    const next = continueButton(page);
    await activate(next);
    await expect(dialog).toContainText(/Agrega entre 5 y 20 fotos/);
    const acknowledge = dialog.getByRole("button", { name: "Entendido" });
    await expect(acknowledge).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(dialog).toBeHidden();
    await expect(next).toBeFocused();

    const choosePhotos = page.getByRole("button", { name: "Seleccionar fotos", exact: true });
    await tabTo(page, choosePhotos, tabKey);
    const chooser = page.waitForEvent("filechooser");
    await page.keyboard.press("Space");
    await (await chooser).setFiles(await photoFiles(page, 1, 5));
    await expect(photoCount(page, 5)).toBeVisible();
    await activate(next);
    await expect(dialog).toBeHidden();
    await activate(page.getByRole("button", { name: "Guardar y salir", exact: true }));
    await expect(page.getByRole("status").filter({ hasText: "Tu borrador está guardado" })).toBeVisible();

    await activate(row);
    await activate(continueButton(page));
    await activate(confirmLocation(page));
    await expect(description).toHaveValue(text);
    await activate(continueButton(page));
    await expect(photoCount(page, 5)).toBeVisible();
  } finally {
    await context.close();
  }
});

test("F1 conserva la reproducción del video anterior al cancelar un reemplazo en proceso", async ({ browser, baseURL }) => {
  test.skip(process.env.MAIA_E2E_VIDEO !== "1", "Requiere el almacén aislado de video");
  test.setTimeout(90_000);
  const owner = await browser.newContext({ baseURL });
  const outsider = await browser.newContext({ baseURL });
  try {
    for (const context of [owner, outsider]) {
      context.setDefaultTimeout(12_000);
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const page = await owner.newPage();
    await enter(page, "owner@maia-e2e.invalid");
    const { csrf_token } = await (await owner.request.get("/api/session")).json();
    const id = randomUUID();
    const list = "/api/capture/requests";
    const path = `${list}/${id}`;
    const title = "Rancho F1 con video";
    const draft = await owner.request.post(list, {
      headers: { "X-CSRFToken": csrf_token },
      data: { id, revision: 0, data: {
        kind: "ranch", title, state: "Jalisco", municipality: "Zapopan", price: "250000",
        location_mode: "reference", location_reference: "Acceso de prueba", rural_identification: "Parcela F1",
        rural_reference: "Plano sintético",
        latitude: 20.73456, longitude: -103.56789,
      } },
    });
    expect(draft.ok(), await draft.text()).toBe(true);
    await page.reload();
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await continueButton(page).click();
    await expect(page.getByLabel("Referencia para localizar el inmueble")).toHaveValue("Acceso de prueba");
    await confirmLocation(page).click();
    await page.getByRole("textbox", { name: /^Descripción/ }).fill("Video sintético para comprobar la reproducción.");
    await continueButton(page).click();

    const media = page.getByRole("region", { name: "Video (opcional)" });
    const video = media.locator("video");
    const pick = media.getByLabel(/^Subir video/);
    async function upload(color: "blue" | "red") {
      const bytes = compose("exec", "-T", "backend", "sh", "-ec",
        `tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT; ffmpeg -v error -y -f lavfi -i color=${color}:s=160x90:r=12 -t 2 -c:v libx264 -pix_fmt yuv420p -f mp4 "$tmp"; base64 "$tmp"`);
      const result = page.waitForResponse(response => new URL(response.url()).pathname === `${path}/upload`
        && response.request().method() === "POST");
      await pick.setInputFiles({ name: `${color}.mp4`, mimeType: "video/mp4", buffer: Buffer.from(bytes, "base64") });
      const response = await result;
      expect(response.ok(), await response.text()).toBe(true);
      const proof = await response.json();
      expect(proof.video.state).toBe("pending");
      return proof.video.attempt_id as string;
    }
    async function play() {
      await expect(video).toBeVisible();
      await video.evaluate(async (element: HTMLVideoElement) => {
        element.muted = true;
        element.load();
        await element.play();
      });
      await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.currentTime)).toBeGreaterThan(0.1);
      await video.evaluate((element: HTMLVideoElement) => element.pause());
    }

    compose("pause", "worker");
    try {
      const previous = await upload("blue");
      django("from worker.capture_video import maintain; maintain(); print('ready')");
      const url = `/api/capture/videos/${previous}`;
      await expect(video).toHaveAttribute("src", url, { timeout: 15_000 });
      await play();
      const originalRange = await owner.request.get(url, { headers: { Range: "bytes=0-127" } });
      expect(originalRange.status()).toBe(206);
      expect((await outsider.request.get(url)).status()).toBe(404);

      const replacement = await upload("red");
      const run = spawn("docker", composeArguments("exec", "-T", "backend", "python", "manage.py", "shell", "-c", `
from datalayer.capture_video import maintain
from worker.capture_video import transcode
def after_download(source, target):
    print('TRANSCODE_READY', flush=True)
    input()
    transcode(source, target)
maintain(after_download)
`), { cwd: ".." });
      let output = "";
      run.stdout.on("data", chunk => { output += chunk.toString(); });
      run.stderr.on("data", chunk => { output += chunk.toString(); });
      const exited = new Promise<number | null>((resolve, reject) => {
        run.once("error", reject);
        run.once("close", resolve);
      });
      try {
        await expect.poll(() => output, { timeout: 15_000 }).toContain("TRANSCODE_READY");
        await expect(video).toHaveAttribute("src", url);
        const cancelled = page.waitForResponse(response => new URL(response.url()).pathname === path
          && response.request().method() === "POST" && response.request().postDataJSON().action === "video_cancel");
        await media.getByRole("button", { name: "Cancelar carga", exact: true }).click();
        const response = await cancelled;
        expect(response.ok(), await response.text()).toBe(true);
        expect((await response.json()).video).toMatchObject({ attempt_id: previous, state: "ready", url });
      } finally {
        if (!run.stdin.destroyed) run.stdin.end("\n");
        expect(await exited, output).toBe(0);
      }
      await expect(media.getByRole("button", { name: "Cancelar carga", exact: true })).toBeHidden();
      await expect(video).toHaveAttribute("src", url);
      const freshRange = await owner.request.get(url, { headers: { Range: "bytes=0-127" } });
      expect(freshRange.status()).toBe(206);
      expect(await freshRange.body()).toEqual(await originalRange.body());
      await play();
      expect((await owner.request.get(`/api/capture/videos/${replacement}`)).status()).toBe(404);
      const keys = django("from datalayer.capture_video_storage import VideoStorage; s = VideoStorage(); "
        + "print(','.join(row['Key'] for row in s.client.list_objects_v2(Bucket=s.bucket).get('Contents', [])))");
      expect(keys).toBe(`capture-videos/ready/${previous}.mp4`);
    } finally {
      compose("unpause", "worker");
    }
  } finally {
    await Promise.all([owner.close(), outsider.close()]);
  }
});

test("el formulario conserva datos y fotos de cuatro familias y permite enviar una solicitud retomada", async ({ browser, baseURL }) => {
  test.setTimeout(120_000);
  const initial = await browser.newContext({ baseURL });
  const resumed = await browser.newContext({ baseURL });
  const other = await browser.newContext({ baseURL });
  try {
    for (const context of [initial, resumed, other]) {
      context.setDefaultTimeout(10_000);
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const page = await initial.newPage();
    await enter(page, "owner@maia-e2e.invalid");
    const suffix = randomUUID().slice(0, 8);
    const drafts = families.map((family, index) => ({
      ...family, title: `${family.kind} ${suffix}`, address: `Dirección de prueba ${index + 10}`,
      price: 245000 + index * 1000, photos: index === 0 ? 4 : 1,
    }));

    for (const draft of drafts) {
      await page.getByRole("button", { name: /Subir mi propiedad/ }).click();
      await page.getByLabel(/^Operación/).selectOption({ label: draft.operation });
      await page.getByLabel("Tipo de inmueble").selectOption({ label: draft.kind });
      if (draft.subtype) await page.getByLabel("Subtipo").selectOption({ label: draft.subtype });
      await continueButton(page).click();
      await expect(page.getByText(/Puedes completar la dirección manualmente/).first()).toBeVisible();
      await page.getByRole("combobox", { name: "Busca la dirección de tu inmueble" }).fill(draft.address);
      await page.getByLabel(/^Estado/).selectOption({ label: "Jalisco" });
      await page.getByLabel("Municipio", { exact: true }).fill("Zapopan");
      await page.getByLabel("Colonia", { exact: true }).fill("Centro");
      await confirmLocation(page).click();
      await page.getByLabel("Recámaras").fill(draft.rooms);
      await page.getByLabel("Título de tu inmueble").fill(draft.title);
      await page.getByLabel("Precio solicitado").fill(String(draft.price));
      await page.getByRole("textbox", { name: /^Descripción/ }).fill(`Descripción de ${draft.title}`);
      await continueButton(page).click();
      await addPhotos(page, 1, draft.photos);
      await page.getByRole("button", { name: "Guardar y salir" }).click();
      await expect(page.getByRole("status").filter({ hasText: "Tu borrador está guardado" })).toBeVisible();
    }

    await page.getByRole("button", { name: "Salir", exact: true }).click();
    await expect(page.getByRole("button", { name: "Iniciar sesión", exact: true })).toBeVisible();
    const stranger = await other.newPage();
    await enter(stranger, "other@maia-e2e.invalid");
    const returning = await resumed.newPage();
    await enter(returning, "owner@maia-e2e.invalid");

    for (const [index, draft] of [...drafts].reverse().entries()) {
      await expect(stranger.getByRole("button", { name: new RegExp(draft.title) })).toHaveCount(0);
      await returning.getByRole("button", { name: new RegExp(draft.title) }).click();
      await expect(returning.getByLabel("Operación").locator("option:checked")).toHaveText(draft.operation);
      await expect(returning.getByLabel("Tipo de inmueble").locator("option:checked")).toHaveText(draft.kind);
      if (draft.subtype) await expect(returning.getByLabel("Subtipo")).toHaveValue(draft.subtype);
      await continueButton(returning).click();
      await expect(returning.getByRole("combobox", { name: "Busca la dirección de tu inmueble" })).toHaveValue(draft.address);
      await expect(returning.getByLabel("Municipio", { exact: true })).toHaveValue("Zapopan");
      await expect(returning.getByLabel("Colonia", { exact: true })).toHaveValue("Centro");
      await confirmLocation(returning).click();
      await expect(returning.getByLabel("Recámaras")).toHaveValue(draft.rooms);
      await expect(returning.getByLabel("Precio solicitado")).toHaveValue(draft.price.toLocaleString("en-US"));
      await expect(returning.getByRole("textbox", { name: /^Descripción/ })).toHaveValue(`Descripción de ${draft.title}`);
      await continueButton(returning).click();
      await expect(photoCount(returning, draft.photos)).toBeVisible();
      const firstPhoto = returning.getByRole("img", { name: "Foto 1 del inmueble" });
      await expect(firstPhoto).toBeVisible();
      const photoUrl = await firstPhoto.getAttribute("src");
      expect(photoUrl).toBeTruthy();
      expect((await returning.request.get(photoUrl!)).status()).toBe(200);
      expect((await stranger.request.get(photoUrl!)).status()).toBe(404);

      if (index < drafts.length - 1) {
        await returning.getByRole("button", { name: "Guardar y salir" }).click();
        await expect(returning.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
      }
    }

    await continueButton(returning).click();
    const error = returning.getByRole("dialog");
    await expect(error.getByText(/Agrega entre 5 y 20 fotos/)).toBeVisible();
    await error.getByRole("button", { name: "Entendido" }).click();
    await addPhotos(returning, 5, 1);
    await continueButton(returning).click();
    await returning.getByLabel("Jardín privado", { exact: true }).check();
    await returning.getByLabel("Estado de conservación").selectOption({ label: "Bueno" });
    await continueButton(returning).click();
    await expect(returning.getByRole("heading", { name: "Revisa tu solicitud" })).toBeVisible();
    await expect(returning.getByRole("heading", { name: drafts[0].title })).toBeVisible();
    await returning.getByLabel("Tu nombre", { exact: true }).fill("Propietario de prueba");
    await returning.getByLabel("Confirmo que el teléfono de mi cuenta está bien escrito").check();
    const submission = returning.waitForResponse(response =>
      /\/api\/capture\/requests\/[^/]+$/.test(response.url()) && response.request().method() === "POST"
      && response.request().postDataJSON().action === "submit",
    );
    await returning.getByRole("button", { name: "Enviar a revisión" }).click();
    const sent = await submission;
    expect(sent.ok()).toBeTruthy();
    expect(await sent.json()).toMatchObject({
      status: "submitted", property_id: null,
      data: { title: drafts[0].title, operation: "sale", is_presale: true, condition: "Bueno", amenities: ["Jardín privado"] },
    });
    await expect(returning.getByRole("status").filter({ hasText: "Recibimos tu propiedad" })).toBeVisible();
  } finally {
    await Promise.all([initial.close(), resumed.close(), other.close()]);
  }
});

test("D3 conserva referencia, punto, plano y fotos tras una edición durante la carga", async ({ browser, baseURL }) => {
  test.setTimeout(65_000);
  const editor = await browser.newContext({ baseURL });
  const parallel = await browser.newContext({ baseURL });
  try {
    for (const context of [editor, parallel]) {
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const page = await editor.newPage();
    const second = await parallel.newPage();
    const portrait = process.env.MAIA_E2E_DEVICE ? page.viewportSize()! : { width: 390, height: 844 };
    await page.setViewportSize(portrait);
    await Promise.all([enter(page, "owner@maia-e2e.invalid"), enter(second, "owner@maia-e2e.invalid")]);
    const session = await (await second.request.get("/api/session")).json();
    const headers = { "X-CSRFToken": session.csrf_token };
    const id = randomUUID();
    const title = "Rancho D3 de referencia sintética";
    const reference = {
      kind: "ranch", title, state: "Jalisco", municipality: "Zapopan",
      location_mode: "reference", location_reference: "Entrada después del puente ficticio",
      rural_identification: "Parcela D3", rural_reference: "Plano sintético",
      latitude: 20.73456, longitude: -103.56789, price: "250000",
    };
    const list = "/api/capture/requests";
    const path = `${list}/${id}`;
    const created = await second.request.post(list, { headers, data: { id, revision: 0, data: reference } });
    expect(created.ok(), await created.text()).toBe(true);
    await page.reload();
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await continueButton(page).click();
    await expect(page.getByLabel("Referencia para localizar el inmueble")).toHaveValue(reference.location_reference);
    if (process.env.MAIA_E2E_DEVICE) await confirmLocation(page).tap();
    else await confirmLocation(page).click();
    const description = page.getByRole("textbox", { name: /^Descripción/ });
    await description.fill("Descripción escrita en la sesión del propietario");
    const layoutWidth = () => page.evaluate(() => document.documentElement.scrollWidth);
    expect(await layoutWidth(), "El borrador cabe en vertical").toBeLessThanOrEqual(portrait.width);
    await page.setViewportSize({ width: portrait.height, height: portrait.width });
    await expect(description).toHaveValue("Descripción escrita en la sesión del propietario");
    expect(await layoutWidth(), "El borrador cabe en horizontal").toBeLessThanOrEqual(portrait.height);
    await continueButton(page).click();

    const pdf = Buffer.from(django(
      "from base64 import b64encode; from io import BytesIO; from pypdf import PdfWriter; "
      + "plan = BytesIO(); writer = PdfWriter(); writer.add_blank_page(width=300, height=300); "
      + "writer.write(plan); print(b64encode(plan.getvalue()).decode())",
    ), "base64");
    await page.getByLabel("Seleccionar archivos de planos").setInputFiles({
      name: "plano-d3.pdf", mimeType: "application/pdf", buffer: pdf,
    });
    const plan = page.getByRole("link", { name: /Ver plano PDF/ });
    await expect(plan).toBeVisible();
    const planUrl = (await plan.getAttribute("href"))!;
    const storedPlan = await second.request.get(planUrl);
    expect(await storedPlan.body()).toEqual(pdf);

    let attempted = 0;
    let savedFirst: { assets: Array<{ id: string; kind: string; url: string }>; revision: number; data: Record<string, unknown> };
    await page.route(`**${path}/upload`, async route => {
      attempted++;
      if (attempted !== 2) {
        await route.continue();
        return;
      }
      savedFirst = await (await second.request.get(path)).json();
      const edit = await second.request.post(list, { headers, data: {
        id, revision: savedFirst.revision, data: { ...savedFirst.data, price: "275000" },
      } });
      expect(edit.ok(), await edit.text()).toBe(true);
      await route.abort();
    });
    const heic = Buffer.from(django(
      "from base64 import b64encode; from io import BytesIO; "
      + "from PIL import Image; from pillow_heif import from_pillow; "
      + "photo = BytesIO(); from_pillow(Image.new('RGB', (240, 320), 'green')).save(photo); "
      + "print(b64encode(photo.getvalue()).decode())",
    ), "base64");
    await selectPhotos(page, 1, 1, [{ name: "foto-2.heic", mimeType: "image/heic", buffer: heic }]);
    const failed = page.locator(".capture-upload-item.is-failed").filter({ hasText: "foto-2.heic" });
    await expect(failed).toBeVisible();
    const first = savedFirst!.assets.find(asset => asset.kind === "photo")!;
    const confirmed = await (await second.request.get(first.url)).body();
    await page.getByRole("dialog").getByRole("button", { name: "Reintentar", exact: true }).click();
    await expect(photoCount(page, 2)).toBeVisible();
    const portraitPhoto = page.getByRole("img", { name: "Foto 2 del inmueble" });
    await expect(portraitPhoto).toHaveJSProperty("naturalWidth", 240);
    await expect(portraitPhoto).toHaveJSProperty("naturalHeight", 320);
    await page.getByRole("button", { name: /Atrás/ }).click();
    await expect(page.getByRole("textbox", { name: /^Descripción/ })).toHaveValue("Descripción escrita en la sesión del propietario");
    await page.getByRole("button", { name: "Guardar y salir" }).click();
    await expect(page.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();
    const latest = await (await second.request.get(path)).json();
    const photos = latest.assets.filter((asset: { kind: string }) => asset.kind === "photo");
    expect(attempted).toBe(3);
    expect(photos).toHaveLength(2);
    expect(photos[0].id).toBe(first.id);
    expect(await (await second.request.get(photos[0].url)).body()).toEqual(confirmed);
    expect((await second.request.get(photos[1].url)).headers()["content-type"]).toBe("image/webp");
    expect(latest.data).toMatchObject({
      latitude: reference.latitude, longitude: reference.longitude,
      location_reference: reference.location_reference,
      description: "Descripción escrita en la sesión del propietario",
    });
    expect(Number(latest.data.price)).toBe(275000);
    expect(await (await second.request.get(planUrl)).body()).toEqual(pdf);
  } finally {
    await Promise.all([editor.close(), parallel.close()]);
  }
});

test("dos sesiones no sobrescriben un borrador y la edición local se recupera al recargar", async ({ browser, baseURL }) => {
  const first = await browser.newContext({ baseURL });
  const second = await browser.newContext({ baseURL });
  try {
    for (const context of [first, second]) {
      context.setDefaultTimeout(10_000);
      await context.route("**/*", route => new URL(route.request().url()).origin === baseURL
        ? route.continue() : route.abort());
    }
    const writer = await first.newPage();
    const stale = await second.newPage();
    await enter(writer, "owner@maia-e2e.invalid");
    await enter(stale, "owner@maia-e2e.invalid");

    const title = `Borrador concurrente ${randomUUID().slice(0, 8)}`;
    const session = await writer.request.get("/api/session");
    expect(session.ok()).toBeTruthy();
    const created = await writer.request.post("/api/capture/requests", {
      headers: { "X-CSRFToken": (await session.json()).csrf_token },
      data: { id: randomUUID(), revision: 0, data: {
        title, description: "Descripción inicial", price: "245000", state: "Jalisco",
        municipality: "Zapopan", neighborhood: "Centro", private_address: "Dirección de prueba 45",
      } },
    });
    expect(created.ok()).toBeTruthy();
    const draft = await created.json();

    for (const page of [writer, stale]) {
      await page.getByRole("button", { name: new RegExp(title) }).click();
      await continueButton(page).click();
      await confirmLocation(page).click();
      await expect(page.getByLabel("Precio solicitado")).toHaveValue("245,000");
    }

    async function save(page: Page, revision: number, expectedStatus: number) {
      const result = page.waitForResponse(response =>
        new URL(response.url()).pathname === "/api/capture/requests"
        && response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Guardar y salir" }).click();
      const response = await result;
      expect(response.request().postDataJSON()).toMatchObject({ id: draft.id, revision });
      expect(response.status()).toBe(expectedStatus);
      return response.json();
    }

    const localDescription = "Descripción que solo edité en la segunda sesión";
    const price = stale.getByLabel("Precio solicitado");
    const description = stale.getByRole("textbox", { name: /^Descripción/ });
    await price.fill("285000");
    await description.fill(localDescription);
    await writer.getByLabel("Precio solicitado").fill("260000");
    const firstSave = await save(writer, draft.revision, 200);
    await expect(writer.getByRole("heading", { name: "Mis propiedades" })).toBeVisible();

    await save(stale, draft.revision, 422);
    await expect(stale.getByRole("dialog").getByText(/La solicitud cambió/)).toBeVisible();
    await expect(price).toHaveValue("285,000");
    await expect(description).toHaveValue(localDescription);

    await stale.reload();
    await continueButton(stale).click();
    await confirmLocation(stale).click();
    await expect(price).toHaveValue("285,000");
    await expect(description).toHaveValue(localDescription);
    await save(stale, draft.revision, 422);
    await stale.getByRole("dialog").getByRole("button", { name: "Entendido" }).click();

    const serverDraft = await writer.request.get(`/api/capture/requests/${draft.id}`);
    expect(serverDraft.ok()).toBeTruthy();
    const current = await serverDraft.json();
    expect(current.revision).toBe(firstSave.revision);
    expect(Number(current.data.price)).toBe(260000);
    expect(current.data.description).toBe("Descripción inicial");

    await stale.getByRole("button", { name: "Actualizar", exact: true }).click();
    await continueButton(stale).click();
    await confirmLocation(stale).click();
    await expect(price).toHaveValue("260,000");
    await description.fill(localDescription);
    const merged = await save(stale, firstSave.revision, 200);
    expect(Number(merged.data.price)).toBe(260000);
    expect(merged.data.description).toBe(localDescription);
  } finally {
    await Promise.all([first.close(), second.close()]);
  }
});
