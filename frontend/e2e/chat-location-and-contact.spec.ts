import { expect, test } from "@playwright/test";
import type { Conversation } from "../src/shared/lib/api";

const conversationId = "00000000-0000-4000-8000-000000000012";
const emptyConversation: Conversation = {
  id: conversationId,
  criteria: { verified_only: false },
  messages: [],
  appointments: [],
  processing: false,
  structured_reply: true,
  contact_registered: false,
  contact_verification_simulated: false,
  automation_paused: false,
  human_requested: false,
  has_interest: false,
  visits_processing: false,
};

const regions = [
  { name: "Guadalajara", latitude: 20.6767, longitude: -103.3476, region: "guadalajara" },
  { name: "Monterrey", latitude: 25.6866, longitude: -100.3161, region: "monterrey" },
  { name: "Mérida", latitude: 20.9674, longitude: -89.5926, region: "merida" },
  { name: "Torreón", latitude: 25.5390, longitude: -103.4480, region: null },
];

for (const { name, latitude, longitude, region } of regions) {
  test(`el chat reconoce la cobertura de ${name} sin enviar coordenadas`, async ({ page }) => {
    await page.addInitScript(({ latitude, longitude }) => {
      Object.defineProperty(navigator.geolocation, "getCurrentPosition", {
      value: (done: (position: { coords: { latitude: number; longitude: number } }) => void) =>
        done({ coords: { latitude, longitude } }),
      });
    }, { latitude, longitude });
    await page.route("**/api/session", route =>
      route.fulfill({ json: { ai_configured: true, csrf_token: "synthetic" } }));
    await page.route("**/api/conversations**", route => route.fulfill({ json: emptyConversation }));

    await page.goto("/");
    await page.getByRole("textbox", { name: "Describe la propiedad que buscas" }).fill("Rentar");
    const request = page.waitForRequest(req => req.url().endsWith("/messages") && req.method() === "POST");
    await page.getByRole("button", { name: "Enviar mensaje" }).click();
    expect((await request).postDataJSON()).toEqual({
      text: "Rentar", client_message_id: expect.any(String), ...(region ? { location_region: region } : {}),
    });
  });
}

test("el formulario de celular alinea campos, permiso y acción en iPhone", async ({ page }) => {
  await page.setViewportSize({ width: 402, height: 760 });
  await page.addInitScript(id => localStorage.setItem("maia-conversation", id), conversationId);
  await page.route("**/api/session", route =>
    route.fulfill({ json: { ai_configured: true, csrf_token: "synthetic" } }));
  await page.route(`**/api/conversations/${conversationId}`, route => route.fulfill({ json: {
    ...emptyConversation,
    has_interest: true,
    active_control: "contact",
    active_message_id: 1,
    messages: [{
      id: 1, role: "assistant", text: "Verifica tu celular.", properties: [], is_error: false,
      presentation: [{ kind: "text", text: "Verifica tu celular." }, { kind: "contact", text: "" }],
    }],
  } satisfies Conversation }));

  await page.goto("/");
  const form = page.locator(".contact-card");
  const phone = form.getByRole("textbox", { name: "Celular", exact: true });
  const name = form.getByRole("textbox", { name: /Nombre/ });
  await phone.fill("3312345678");
  await name.fill("Persona de prueba");
  const contact = await form.evaluate(card => {
    const bounds = (selector: string) => card.querySelector(selector)!.getBoundingClientRect();
    const phoneRect = bounds("input[name=phone]");
    const nameRect = bounds("input[name=name]");
    const submit = bounds("button[type=submit]");
    const optIn = bounds("input[type=checkbox]");
    const copy = bounds(".contact-consent span");
    const optional = bounds("small");
    const nameLabel = bounds("label:has(input[name=name]) > span");
    return {
      fieldsAlign: Math.abs(phoneRect.left - nameRect.left) < 1 &&
        Math.abs(nameRect.left - submit.left) < 1 && Math.abs(nameRect.right - submit.right) < 1,
      consentAligned: Math.abs(optIn.left - nameRect.left) < 1 && Math.abs(optIn.top - copy.top) < 4,
      optionalInline: optional.top >= nameLabel.top && optional.bottom <= nameLabel.bottom + 1,
      fits: card.scrollWidth === card.clientWidth,
    };
  });
  expect(contact).toEqual({ fieldsAlign: true, consentAligned: true, optionalInline: true, fits: true });
});
