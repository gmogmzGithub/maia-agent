"use client";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";
import ErrorNotice from "@/shared/components/ErrorFeedback";
import MoneyInput from "@/shared/components/MoneyInput";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SearchResult } from "@/shared/lib/api";
import type { components } from "@/shared/lib/api-schema";
import type { Catalog } from "@/shared/lib/capture";
import PropertyCard from "@/shared/components/PropertyCard";
import "@/main-website/styles/inventory.css";

type Municipality = components["schemas"]["PublicMunicipality"];
const municipalityOrder = new Intl.Collator("es-MX");

function municipalityKey({ municipality, state }: Municipality) {
  return JSON.stringify([municipality, state]);
}

function municipalityOptions(municipalities: Municipality[]) {
  const counts = new Map<string, number>();
  for (const { municipality } of municipalities) {
    counts.set(municipality, (counts.get(municipality) ?? 0) + 1);
  }
  return [["", "Todo México"] as const, ...municipalities.map((place) => [
    municipalityKey(place),
    counts.get(place.municipality) === 1
      ? place.municipality
      : `${place.municipality}, ${place.state || "estado sin indicar"}`,
  ] as const)];
}

const basicKinds = {
  house: { label: "Casa" },
  apartment: { label: "Departamento" },
  land: { label: "Terreno" },
};

export default function Inventory() {
  const reads = useRef(0);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [municipality, setMunicipality] = useState("");
  const [municipalities, setMunicipalities] = useState<Municipality[] | null>(null);
  const [currency, setCurrency] = useState("MXN");
  const [page, setPage] = useState(0);
  const load = useCallback(
    async (filters: string, offset = 0, append = false) => {
      const read = ++reads.current;
      setError("");
      setLoading(true);
      try {
        const data = await api<SearchResult>(
          `/properties?${filters}${filters ? "&" : ""}offset=${offset}`,
        );
        if (read !== reads.current) return;
        setResult((prev) =>
          append && prev
            ? { ...data, results: [...prev.results, ...data.results] }
            : data,
        );
        setPage(offset);
      } catch (e) {
        if (read !== reads.current) return;
        setError(
          e instanceof Error
            ? e.message
            : "No pudimos consultar el inventario.",
        );
      } finally {
        if (read === reads.current) setLoading(false);
      }
    },
    [],
  );
  useEffect(() => {
    void load("");
    void api<Catalog>("/capture/catalog")
      .then(setCatalog)
      .catch(() => {});
  }, [load]);

  const liveState = useLiveRefresh(async () => {
    const read = reads.current;
    let data = await api<SearchResult>(`/properties?${query}${query ? "&" : ""}offset=0`);
    const results = [...data.results];
    while (data.next_offset !== null && data.next_offset <= page) {
      data = await api<SearchResult>(`/properties?${query}${query ? "&" : ""}offset=${data.next_offset}`);
      results.push(...data.results);
    }
    if (read === reads.current) setResult({ ...data, results: [...new Map(results.map(row => [row.id, row])).values()] });
  }, !loading);

  useLiveRefresh(async () => {
    const places = await api<Municipality[]>("/properties/municipalities");
    places.sort((a, b) => municipalityOrder.compare(a.municipality, b.municipality)
      || municipalityOrder.compare(a.state, b.state));
    const keys = new Set(places.map(municipalityKey));
    setMunicipalities(places);
    setMunicipality((selected) => selected && !keys.has(selected) ? "" : selected);
  });

  useEffect(() => {
    if (!municipalities) return;
    const params = new URLSearchParams(query);
    const city = params.get("municipality");
    const state = params.get("state") ?? "";
    if (!city || municipalities.some((place) => place.municipality === city && place.state === state)) return;
    params.delete("municipality");
    params.delete("state");
    const nextQuery = params.toString();
    setQuery(nextQuery);
    void load(nextQuery);
  }, [load, municipalities, query]);
  return (
    <section id="inventario" className="inventory-section inventory-editorial">
      <div className="section-heading">
        <div>
          <h2>Explora el inventario</h2><LiveStatus state={liveState} />
        </div>
        <p><Link href="/propiedades/casas-en-zapopan">Casas en Zapopan</Link></p>
      </div>
      <form
        className="filter-bar"
        onSubmit={(e) => {
          e.preventDefault();
          const values = new FormData(e.currentTarget);
          const params = new URLSearchParams();
          values.delete("municipality");
          values.forEach((v, k) => {
            if (String(v).trim()) params.set(k, String(v));
          });
          const place = municipalities?.find((place) => municipalityKey(place) === municipality);
          if (place) {
            params.set("municipality", place.municipality);
            params.set("state", place.state);
          }
          if (params.get("operation") === "presale") {
            params.set("operation", "sale");
            params.set("is_presale", "true");
          }
          const q = params.toString();
          setQuery(q);
          void load(q);
        }}
      >
        <label>
          Operación
          <select name="operation">
            <option value="">Venta y renta</option>
            <option value="rent">Renta</option>
            <option value="sale">Venta</option>
            <option value="presale">Preventa</option>
          </select>
        </label>
        <label>
          Tipo
          <select name="kind">
            <option value="">Todos los inmuebles</option>
            {Object.entries(
              catalog?.kinds || {
                house: { label: "Casa" },
                apartment: { label: "Departamento" },
                land: { label: "Terreno" },
              },
            ).map(([key, value]) => (
              <option key={key} value={key}>
                {value.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Municipio
          <select name="municipality" value={municipality} onChange={(event) => setMunicipality(event.target.value)}>
            {municipalityOptions(municipalities ?? []).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Moneda
          <select
            name="currency"
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
          >
            <option>MXN</option>
            <option>USD</option>
          </select>
        </label>
        <label>
          Presupuesto máximo
          <MoneyInput name="max_price" currency={currency} min="0" />
        </label>
        <button className="button primary" type="submit" disabled={loading}>
          Buscar <span aria-hidden="true">↗</span>
        </button>
      </form>
      {error && (
        <ErrorNotice retry={() => void load(query, page)}>
          {error}{" "}
          <button
            className="link-button"
            onClick={() => void load(query, page)}
          >
            Reintentar
          </button>
        </ErrorNotice>
      )}
      {result && !error && (
        <p className="result-count" aria-live="polite">
          {result.total}{" "}
          {result.total === 1
            ? "propiedad encontrada"
            : "propiedades encontradas"}
        </p>
      )}
      {loading && !result && (
        <div className="empty-state">Consultando propiedades…</div>
      )}
      {result && !result.total && !error && (
        <div className="empty-state">
          <h3>Aún no hay propiedades con estos filtros.</h3>
          <p>Prueba otra búsqueda o cuéntale a Maia qué necesitas.</p>
        </div>
      )}
      {!error && (
        <div className="property-grid">
          {result?.results.map((p) => (
            <PropertyCard key={p.id} property={p} />
          ))}
        </div>
      )}
      {result?.next_offset != null && !error && (
        <div className="load-more">
          <button
            className="button secondary"
            disabled={loading}
            onClick={() => void load(query, result.next_offset!, true)}
          >
            {loading ? "Buscando…" : "Ver más propiedades"}
          </button>
        </div>
      )}
    </section>
  );
}
