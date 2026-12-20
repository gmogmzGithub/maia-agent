"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/shared/lib/api";
import type { CaptureData } from "@/shared/lib/capture";
import "@/shared/styles/description-suggestion.css";

const publicFactFields = [
  "kind", "subtype", "bedrooms", "bathrooms", "half_bathrooms", "parking",
  "area_m2", "land_m2", "private_m2", "floors", "condition", "amenities",
  "furnished", "accepts_pets", "near_schools",
];

export default function DescriptionSuggestion({
  label = "Descripción",
  value,
  onChange,
  readFacts,
  disabled = false,
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  readFacts: (form: HTMLFormElement | null) => CaptureData;
  disabled?: boolean;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [suggestion, setSuggestion] = useState<{ text: string; source: string } | null>(null);
  const request = useRef<AbortController | null>(null);
  function snapshot(form: HTMLFormElement | null) {
    const input = readFacts(form);
    return JSON.stringify({
      ...Object.fromEntries(publicFactFields.map((field) => [field, input[field]])),
      description: value,
    });
  }

  useEffect(() => () => request.current?.abort(), []);

  async function suggest(form: HTMLFormElement | null) {
    if (request.current) return;
    const controller = new AbortController();
    const source = snapshot(form);
    request.current = controller;
    setPending(true);
    setError("");
    setSuggestion(null);
    try {
      const result = await api<{ description: string }>("/capture/description-suggestion", {
        method: "POST",
        body: source,
        signal: controller.signal,
      });
      setSuggestion({ text: result.description, source });
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(cause instanceof Error ? cause.message : "No pudimos preparar la sugerencia.");
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <div className="description-suggestion">
      <label>
        {label}
        <textarea name="description" rows={5} maxLength={5000} value={value}
          onChange={(event) => onChange(event.target.value)} />
      </label>
      <button type="button" className="button secondary" disabled={disabled || pending}
        onClick={(event) => void suggest(event.currentTarget.form)}>
        <span aria-hidden="true">✦</span> Sugerir con Maia
      </button>
      {pending && <p role="status">Maia está preparando un borrador…</p>}
      {error && <p role="alert">{error}</p>}
      {suggestion && (
        <section className="description-preview" aria-label="Sugerencia de Maia">
          <p role="status">{suggestion.text}</p>
          <div className="description-preview-actions">
            <button type="button" className="button primary" disabled={disabled}
              onClick={(event) => {
                if (suggestion.source !== snapshot(event.currentTarget.form)) {
                  setError("La ficha cambió. Pide una sugerencia nueva con los datos actuales.");
                } else {
                  onChange(suggestion.text);
                  setError("");
                }
                setSuggestion(null);
              }}>
              Usar este texto
            </button>
            <button type="button" className="button secondary" disabled={disabled}
              onClick={() => setSuggestion(null)}>
              Descartar
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
