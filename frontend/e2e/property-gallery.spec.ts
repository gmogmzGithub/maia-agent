import { expect, test } from "@playwright/test";
import { django } from "./lab";

test("las fotos de una ficha se abren, navegan y amplían", async ({ page }) => {
  const pixel = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jC8cAAAAASUVORK5CYII=",
    "base64",
  );
  await page.route("**/fixture-foto-*.png", route =>
    route.fulfill({ contentType: "image/png", body: pixel }),
  );
  const id = Number(django(
    'from datalayer.models import Property; '
    + 'print(Property.objects.create(title="Casa para probar la galería", operation="sale", '
    + 'kind="house", municipality="Zapopan", published=True, '
    + 'photos=["/fixture-foto-1.png", "/fixture-foto-2.png", "/fixture-foto-3.png"]).pk)',
  ));
  await page.goto(`/propiedades/${id}`);
  const cover = page.getByRole("button", { name: "Ver las 3 fotos" });
  const gallery = page.getByRole("dialog", { name: "Casa para probar la galería" });
  await cover.click();
  await expect(gallery.getByText("Foto 1 de 3")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(gallery.getByText("Foto 2 de 3")).toBeVisible();
  await gallery.getByRole("button", { name: "Ampliar foto", exact: true }).click();
  await expect(gallery.getByRole("button", { name: "Restablecer tamaño" })).toHaveText("150%");
  await gallery.getByRole("button", { name: "Ir a la foto 3" }).click();
  await expect(gallery.getByText("Foto 3 de 3")).toBeVisible();
  await expect(gallery.getByRole("button", { name: "Restablecer tamaño" })).toHaveText("100%");
  await page.keyboard.press("Escape");
  await expect(gallery).toBeHidden();
  await expect(cover).toBeFocused();
  await page.getByRole("button", { name: "Ampliar foto 2", exact: true }).click();
  await expect(gallery.getByText("Foto 2 de 3")).toBeVisible();
});
