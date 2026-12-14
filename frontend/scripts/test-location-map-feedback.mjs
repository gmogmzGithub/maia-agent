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
dom.window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
dom.window.HTMLDialogElement.prototype.close = function () { this.open = false; };
const require = createRequire(import.meta.url);
const React = require("react");
const { act } = React;
const { createRoot } = await import("react-dom/client");
const loaded = new Map();
let request;
function load(path) {
  if (loaded.has(path)) return loaded.get(path);
  const compiled = new Module(path);
  compiled.require = name => {
    if (name === "@/shared/lib/api") return { api: (...args) => request(...args) };
    if (name === "@/shared/lib/google-maps") return { loadGoogleMaps: () => { throw new Error("SDK must not load without configuration"); } };
    if (name === "@/shared/lib/form-feedback") return load("src/shared/lib/form-feedback.ts");
    if (name === "@/shared/components/ErrorFeedback") return load("src/shared/components/ErrorFeedback.tsx");
    return require(name);
  };
  compiled._compile(ts.transpileModule(readFileSync(path, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, path);
  loaded.set(path, compiled.exports);
  return compiled.exports;
}
const { ErrorFeedbackProvider } = load("src/shared/components/ErrorFeedback.tsx");
const LocationMap = load("src/shared/components/LocationMap.tsx").default;
after(() => dom.window.close());

test("entering location with unavailable maps keeps the form usable without opening an error dialog", async () => {
  request = async () => { throw new Error("El mapa todavía no está disponible."); };
  const container = document.createElement("div");
  document.querySelector("main").append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(React.createElement(ErrorFeedbackProvider, null,
      React.createElement("form", null,
        React.createElement("input", { name: "municipality", defaultValue: "Zapopan" }),
        React.createElement(LocationMap, { latitude: null, longitude: null, onChange() {} }),
      ),
    )));
    assert.match(document.querySelector(".location-map-wrap").textContent, /mapa/);
    assert.match(document.querySelector(".location-map-wrap").textContent, /dirección manualmente/);
    assert.equal(document.querySelector("dialog").open, false, "Mounting step 2 must not open No pudimos continuar");
    assert.equal(document.querySelector("[name=municipality]").value, "Zapopan");
  } finally {
    await act(async () => root.unmount());
    container.remove();
  }
});

test("an actionable form error still opens the shared error dialog", async () => {
  const container = document.createElement("div");
  document.querySelector("main").append(container);
  const root = createRoot(container);
  const ErrorNotice = load("src/shared/components/ErrorFeedback.tsx").default;
  try {
    await act(async () => root.render(React.createElement(ErrorFeedbackProvider, null,
      React.createElement(ErrorNotice, null, "Completa la dirección antes de enviar."),
    )));
    assert.equal(document.querySelector("dialog").open, true);
    assert.match(document.querySelector("dialog").textContent, /Completa la dirección/);
  } finally {
    await act(async () => root.unmount());
    container.remove();
  }
});
