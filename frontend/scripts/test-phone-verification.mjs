import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire, Module } from "node:module";
import { test, after } from "node:test";
import { JSDOM } from "jsdom";
import ts from "typescript";

const dom = new JSDOM("<!doctype html><main></main>", { url: "https://example.test" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const require = createRequire(import.meta.url);
const React = require("react");
const { act } = React;
const { createRoot } = await import("react-dom/client");
let request;
const sharedApi = {
  api: (...args) => request(...args),
  ApiError: class extends Error {},
  session: async () => ({}),
  money: String,
};
function load(path, imports = {}) {
  const source = ts.transpileModule(readFileSync(path, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const compiled = new Module(path);
  compiled.require = name => {
    if (name in imports) return imports[name];
    if (name === "@/shared/lib/api" || name === "./api") return sharedApi;
    if (name === "@/shared/components/ErrorFeedback")
      return { default: ({ children }) => React.createElement("p", { role: "alert" }, children) };
    return require(name);
  };
  compiled._compile(source, path);
  return compiled.exports;
}
const PhoneVerification = load("src/main-website/components/PhoneVerification.tsx").default;
const challenge = () => ({ id: "pending", status: "sent", expires_at: new Date(Date.now() + 300000).toISOString(), resend_at: new Date(Date.now() + 60000).toISOString() });
const deferred = () => {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
};
const button = text => [...document.querySelectorAll("button")].find(node => node.textContent.includes(text));
const click = node => node.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true }));
async function code(value) {
  const input = document.querySelector("input");
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, "value").set.call(input, value);
    input.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
  });
}
async function mount(onVerified = () => {}) {
  const container = document.createElement("div");
  document.querySelector("main").append(container);
  const root = createRoot(container);
  const render = async (phone = "+523312345678", identity = {}) => act(async () => {
    root.render(React.createElement(PhoneVerification, { phone, purpose: "owner", onVerified, ...identity }));
  });
  await render();
  return { render, close: async () => { await act(async () => root.unmount()); container.remove(); } };
}
after(() => dom.window.close());

test("development mode labels the simulation and shows its generated code", async () => {
  request = async (_, init) => {
    const data = JSON.parse(init.body);
    return data.action === "status" ? { id: null, simulated: true }
      : { ...challenge(), status: "simulated", simulated: true, development_code: "654321" };
  };
  const view = await mount();
  try {
    assert.match(document.body.textContent, /No enviaremos mensajes/);
    await act(async () => click(button("Generar código de prueba")));
    assert.equal(document.querySelector("output").textContent, "654321");
    assert.doesNotMatch(document.body.textContent, /WhatsApp aceptó el envío/);
  } finally { await view.close(); }
});

test("mount restores a pending code without sending and exposes the resend wait", async () => {
  const calls = [];
  request = async (_, init) => { calls.push(JSON.parse(init.body)); return challenge(); };
  const view = await mount();
  try {
    assert.deepEqual(calls.map(call => call.action), ["status"]);
    assert.equal(button("Solicitar otro").disabled, true);
    assert.equal(button("Verificar celular").disabled, true);
  } finally { await view.close(); }
});

test("double clicks send one request and a valid code updates the owner", async () => {
  const sending = deferred();
  const calls = [], verified = [];
  const account = { email: "owner@example.test", phone: "+523312345678", verified: true, phone_verified: true };
  request = async (_, init) => {
    const data = JSON.parse(init.body);
    calls.push(data);
    if (data.action === "status") return { id: null };
    if (data.action === "start") return sending.promise;
    return { account };
  };
  const view = await mount(value => verified.push(value));
  try {
    await act(async () => { const send = button("Recibir código"); click(send); click(send); });
    assert.equal(calls.filter(call => call.action === "start").length, 1);
    await act(async () => sending.resolve(challenge()));
    await code("123456");
    await act(async () => click(button("Verificar celular")));
    assert.equal(calls.at(-1).code, "123456");
    assert.deepEqual(verified, [account]);
  } finally { await view.close(); }
});

test("a response for the previous phone cannot verify the current phone", async () => {
  const confirming = deferred();
  const verified = [];
  request = async (_, init) => {
    const data = JSON.parse(init.body);
    if (data.action === "status") return challenge();
    return confirming.promise;
  };
  const view = await mount(value => verified.push(value));
  try {
    await code("123456");
    await act(async () => click(button("Verificar celular")));
    await view.render("+523312345679");
    await act(async () => confirming.resolve({ account: { phone_verified: true } }));
    assert.deepEqual(verified, []);
    assert.match(document.body.textContent, /523312345679/);
  } finally { await view.close(); }
});

for (const [label, identity] of [
  ["account", { subjectId: "other@example.test" }],
  ["conversation", { purpose: "contact", conversationId: "other-conversation" }],
]) {
  test(`a late confirmation cannot cross ${label} identity without remounting the caller`, async () => {
    const confirming = deferred();
    const verified = [];
    request = async (_, init) => JSON.parse(init.body).action === "status" ? challenge() : confirming.promise;
    const view = await mount(value => verified.push(value));
    try {
      await code("123456");
      await act(async () => click(button("Verificar celular")));
      await view.render("+523312345678", identity);
      assert.equal(document.querySelector("input").value, "");
      await act(async () => confirming.resolve({ account: { phone_verified: true } }));
      assert.deepEqual(verified, []);
    } finally { await view.close(); }
  });
}

for (const action of ["status", "start"]) {
  test(`a late ${action} cannot restore a challenge from the previous phone`, async () => {
    const pending = deferred();
    request = async (_, init) => {
      const data = JSON.parse(init.body);
      return data.phone === "+523312345678" && data.action === action ? pending.promise : { id: null };
    };
    const view = await mount();
    try {
      if (action === "start") await act(async () => click(button("Recibir código")));
      await view.render("+523312345679");
      await act(async () => pending.resolve({ ...challenge(), simulated: true, development_code: "654321" }));
      assert.equal(document.querySelector("input"), null);
      assert.equal(document.querySelector("output"), null);
      assert.equal(button("Recibir código").disabled, false);
    } finally { await view.close(); }
  });
}

test("Revisión invites verification, allows saving a draft and waits for explicit submission", async () => {
  globalThis.sessionStorage = dom.window.sessionStorage;
  const captureApi = load("src/shared/lib/capture.ts");
  const ownerDraft = load("src/main-website/lib/owner-draft.ts");
  const ownerPhone = load("src/main-website/components/OwnerPhone.tsx", { "./PhoneVerification": { default: PhoneVerification } });
  const inactive = { default: () => null };
  const routes = load("src/shared/lib/site-routes.ts", { "../../../website-routes.json": { default: require("../website-routes.json") } });
  const OwnerCapture = load("src/main-website/pages/OwnerCapture.tsx", {
    "@/shared/lib/site-routes": routes,
    "@/shared/hooks/useLiveRefresh": load("src/shared/hooks/useLiveRefresh.ts"),
    "@/shared/components/LiveStatus": load("src/shared/components/LiveStatus.tsx"),
    "@/main-website/components/OwnerPhone": ownerPhone,
    "@/main-website/components/OwnerPendingActions": load("src/main-website/components/OwnerPendingActions.tsx"),
    "@/main-website/components/OwnerNoticeStatus": load("src/main-website/components/OwnerNoticeStatus.tsx"),
    "@/main-website/components/OwnerUpdates": load("src/main-website/components/OwnerUpdates.tsx", {"./OwnerNoticeStatus": load("src/main-website/components/OwnerNoticeStatus.tsx")}),
    "@/main-website/lib/owner-capture-journey": load("src/main-website/lib/owner-capture-journey.ts", { "./owner-draft": ownerDraft }),
    "@/main-website/lib/owner-draft": ownerDraft,
    "@/shared/lib/capture": captureApi,
    "@/main-website/lib/capture-upload-queue": { DEFAULT_UPLOAD_LIMITS: { min_photos: 5, max_photos: 20 } },
    "@/main-website/hooks/useCaptureUploads": {
      useCaptureUploads: () => ({ running: false, unfinished: false, items: [], queue: {}, confirmDiscard: () => true }),
    },
    "@/shared/styles/capture.css": {},
    "@/shared/styles/property-amenities.css": {},
    "@/shared/components/Header": inactive,
    "@/shared/components/SiteLink": load("src/shared/components/SiteLink.tsx", { "@/shared/lib/site-routes": routes }),
    "@/shared/components/MoneyInput": inactive,
    "@/shared/components/DescriptionSuggestion": inactive,
    "@/shared/components/LocationFields": inactive,
    "@/shared/components/PropertyVideo": inactive,
    "@/main-website/components/OwnerAccount": inactive,
    "@/main-website/components/CaptureMedia": inactive,
    "@/main-website/components/CaptureVideo": inactive,
  }).default;
  let account = { email: "review@example.test", phone: "+523312345678", verified: true, phone_verified: false };
  let draft = {
    id: "review-test", status: "draft", revision: 1, updated_at: "2026-01-01",
    assets: [],
    data: { ...captureApi.initialData, title: "Casa de prueba", name: "Titular de prueba" },
  };
  const actions = [];
  request = async (path, init) => {
    const data = init?.body ? JSON.parse(init.body) : {};
    if (path === "/capture/catalog") return { kinds: { house: { label: "Casa", subtypes: [] } }, states: [], amenities: {}, conditions: [] };
    if (path === "/capture/account") return { account };
    if (path === "/capture/requests" && !init) return { captures: [draft] };
    if (path === "/capture/requests" && init?.method === "POST") {
      actions.push("save");
      return draft = { ...draft, data: data.data, revision: draft.revision + 1 };
    }
    if (path === "/capture/requests/review-test" && data.action === "submit") {
      actions.push("submit");
      return draft = { ...draft, status: "submitted" };
    }
    if (path === "/phone-verification" && data.action === "status") return { id: null, simulated: true };
    if (path === "/phone-verification" && data.action === "start") {
      actions.push("start");
      return { ...challenge(), status: "simulated", simulated: true, development_code: "654321" };
    }
    if (path === "/phone-verification" && data.action === "confirm") {
      assert.equal(data.code, "654321");
      actions.push("confirm");
      account = { ...account, phone_verified: true, phone_verification_simulated: true };
      return { account };
    }
    throw new Error("Unexpected request: " + path);
  };
  const container = document.createElement("div");
  document.querySelector("main").append(container);
  const root = createRoot(container);
  const press = text => act(async () => click(button(text)));
  const openReview = async () => {
    await press("Casa de prueba");
    await press("Revisión");
  };
  try {
    await act(async () => root.render(React.createElement(OwnerCapture)));
    await openReview();
    assert.match(document.querySelector("fieldset #owner-phone h3").textContent, /Verifica tu celular para enviar/);
    assert.equal(document.querySelectorAll("#owner-phone").length, 1);
    assert.equal(button("Enviar a revisión"), undefined);
    assert.equal(document.querySelector('[role="alert"]'), null);
    assert.deepEqual(actions, []);
    await press("Guardar y salir");
    assert.deepEqual(actions, ["save"]);
    await openReview();
    await press("Generar código de prueba");
    assert.equal(document.querySelector("output").textContent, "654321");
    const otp = document.querySelector('[autocomplete="one-time-code"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, "value").set.call(otp, "654321");
      otp.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
    });
    await press("Verificar celular");
    assert.match(document.querySelector("#owner-phone").textContent, /verificación simulada para pruebas/);
    assert.ok(button("Enviar a revisión"));
    assert.deepEqual(actions, ["save", "start", "confirm"]);
    await act(async () => click(document.querySelector('fieldset input[type="checkbox"]')));
    await press("Enviar a revisión");
    assert.deepEqual(actions, ["save", "start", "confirm", "save", "submit"]);
  } finally {
    await act(async () => root.unmount());
    container.remove();
    sessionStorage.clear();
  }
});
