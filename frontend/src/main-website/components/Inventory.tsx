"use client";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";
import ErrorNotice from "@/shared/components/ErrorFeedback";
import MoneyInput from "@/shared/components/MoneyInput";

import Link from "@/shared/components/SiteLink";
import { useEffect, useState, useSyncExternalStore } from "react";
import InventoryLocation from "@/main-website/components/InventoryLocation";
import { exactLocation, inventoryLocations, locationOrder, municipalityKey, type LocationOption, type Municipality } from "@/main-website/lib/inventory-locations";
import { readInventoryFilterSession, writeInventoryFilterSession } from "@/main-website/lib/inventory-filter-session";
import { InventoryReading } from "@/main-website/lib/inventory-reading";
import type { InventoryRegion } from "@/main-website/lib/inventory-regions";
import { api, type SearchResult } from "@/shared/lib/api";
import type { components } from "@/shared/lib/api-schema";
import PropertyCard from "@/shared/components/PropertyCard";
import "@/main-website/styles/inventory.css";

const operations = [
  ["", "Venta y renta"],
  ["rent", "Renta"],
  ["sale", "Venta"],
  ["presale", "Preventa"],
] as const;

const currencies = [["MXN", "MXN"], ["USD", "USD"]] as const;

type PropertyType = components["schemas"]["PublicPropertyType"];
type FilterOption = readonly [string, string];

function FilterSelect({ label, name, options, value, onChange }: {
  label: string;
  name?: string;
  options: readonly FilterOption[];
  value: string;
  onChange: (value: string) => void;
}) {
  const selected = options.find(([key]) => key === value);
  return (
    <label>
      {label}
      <span className="filter-select">
        <select name={name} value={value} onChange={(event) => onChange(event.target.value)}>
          {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
        <span className="filter-select-value" aria-hidden="true">
          <span>{selected?.[1] ?? options[0]?.[1]}</span>
        </span>
      </span>
    </label>
  );
}

function fetchPage(filters: string, offset: number) {
  const params = new URLSearchParams(filters);
  params.set("limit", "6");
  params.set("offset", String(offset));
  return api<SearchResult>(`/properties?${params}`);
}

export default function Inventory({ priorityRegion, locationNotice }: {
  priorityRegion: InventoryRegion | null;
  locationNotice: string;
}) {
  const [reading] = useState(() => new InventoryReading(fetchPage));
  const { result, appliedRegion, error, loading } = useSyncExternalStore(reading.subscribe, reading.snapshot, reading.snapshot);
  const [query, setQuery] = useState("");
  const [operation, setOperation] = useState("");
  const [kind, setKind] = useState("");
  const [propertyTypes, setPropertyTypes] = useState<PropertyType[]>([]);
  const [location, setLocation] = useState({ key: "", text: "", refinement: "" });
  const [showRefinement, setShowRefinement] = useState(false);
  const [invalidLocation, setInvalidLocation] = useState(false);
  const [municipalities, setMunicipalities] = useState<Municipality[]>([]);
  const [currency, setCurrency] = useState("MXN");
  const [maxPrice, setMaxPrice] = useState("");
  const [restored, setRestored] = useState(false);

  useEffect(() => {
    const saved = readInventoryFilterSession();
    if (saved) {
      setQuery(saved.query);
      setOperation(saved.operation);
      setKind(saved.kind);
      setCurrency(saved.currency);
      setMaxPrice(saved.maxPrice);
      setLocation(saved.location);
      setShowRefinement(saved.showRefinement);
    }
    setRestored(true);
  }, []);

  useEffect(() => {
    if (restored) void reading.search(query, priorityRegion);
  }, [reading, query, priorityRegion, restored]);
  useEffect(() => {
    if (restored) writeInventoryFilterSession({ query, operation, kind, currency, maxPrice, location, showRefinement });
  }, [restored, query, operation, kind, currency, maxPrice, location, showRefinement]);

  const liveState = useLiveRefresh(reading.refresh, !loading && !error);
  useLiveRefresh(async () => {
    const types = await api<PropertyType[]>("/properties/types");
    const kinds = new Set<string>(types.map(({ kind }) => kind));
    setPropertyTypes(types);
    setKind((selected) => selected && !kinds.has(selected) ? "" : selected);
    setQuery((current) => {
      const params = new URLSearchParams(current);
      const selected = params.get("kind");
      if (!selected || kinds.has(selected)) return current;
      params.delete("kind");
      return params.toString();
    });
  }, restored);
  useLiveRefresh(async () => {
    const places = await api<Municipality[]>("/properties/municipalities");
    const options = inventoryLocations(places);
    const keys = new Set(options.map(({ key }) => key));
    setMunicipalities(places);
    setLocation((current) => {
      if (current.key && !keys.has(current.key)) return { key: "", text: "", refinement: "" };
      if (current.refinement && !keys.has(current.refinement)) return { ...current, refinement: "" };
      return current;
    });
    setQuery((current) => {
      const params = new URLSearchParams(current);
      const city = params.get("municipality");
      const state = params.get("state");
      const metropolis = params.get("metropolis");
      if (city && !keys.has(municipalityKey({ municipality: city, state: state ?? "" }))) {
        params.delete("municipality");
        if (state !== "Ciudad de México" || metropolis) params.delete("state");
      }
      if (metropolis && !keys.has(new URLSearchParams({ metropolis }).toString())) {
        params.delete("metropolis");
        params.delete("municipality");
        params.delete("state");
      }
      if (!params.has("municipality") && state === "Ciudad de México"
        && !keys.has(new URLSearchParams({ state }).toString())) {
        params.delete("state");
      }
      return params.toString();
    });
  }, restored);

  const locations = inventoryLocations(municipalities);
  const selectedLocation = locations.find(({ key }) => key === location.key);
  const areaName = selectedLocation?.label === "CDMX" ? "alcaldía" : "municipio";
  const typeOptions = [...propertyTypes]
    .sort((a, b) => locationOrder.compare(a.label, b.label))
    .map(({ kind, label }) => [kind, label] as const);

  function selectLocation(option: LocationOption) {
    setLocation({ key: option.key, text: option.label, refinement: "" });
    setInvalidLocation(false);
    setShowRefinement(false);
  }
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
          values.forEach((v, k) => {
            if (String(v).trim()) params.set(k, String(v));
          });
          const place = selectedLocation ?? exactLocation(locations, location.text);
          if (location.text.trim() && !place) {
            setInvalidLocation(true);
            return;
          }
          if (place) {
            if (!selectedLocation) selectLocation(place);
            for (const [key, value] of new URLSearchParams(place.key)) params.set(key, value);
            for (const [key, value] of new URLSearchParams(location.refinement)) params.set(key, value);
          }
          if (params.get("operation") === "presale") {
            params.set("operation", "sale");
            params.set("is_presale", "true");
          }
          const q = params.toString();
          if (q === query) void reading.search(query, priorityRegion, true);
          else setQuery(q);
        }}
      >
        <FilterSelect label="Operación" name="operation" options={operations} value={operation} onChange={setOperation} />
        <FilterSelect
          label="Tipo"
          name="kind"
          options={[["", "Todos los tipos"], ...typeOptions]}
          value={kind}
          onChange={setKind}
        />
        <div className="inventory-location-filter">
          <InventoryLocation
            options={locations}
            text={location.text}
            selected={location.key}
            invalid={invalidLocation}
            onChange={(text) => {
              setLocation({ key: "", text, refinement: "" });
              setInvalidLocation(false);
              setShowRefinement(false);
            }}
            onSelect={selectLocation}
          />
          {selectedLocation?.areas && (
            <div className="inventory-location-refinement">
              {!showRefinement ? (
                <button className="link-button" type="button" onClick={() => setShowRefinement(true)}>
                  Afinar por {areaName}
                </button>
              ) : (
                <FilterSelect
                  label={areaName === "alcaldía" ? "Alcaldía" : "Municipio"}
                  options={[
                    ["", selectedLocation.label === "CDMX" ? "Todas las alcaldías" : "Toda la zona"],
                    ...selectedLocation.areas.map(({ key, label }) => [key, label] as const),
                  ]}
                  value={location.refinement}
                  onChange={(refinement) => setLocation((current) => ({ ...current, refinement }))}
                />
              )}
            </div>
          )}
        </div>
        <FilterSelect label="Moneda" name="currency" options={currencies} value={currency} onChange={setCurrency} />
        <label>
          Presupuesto máximo
          <MoneyInput
            name="max_price"
            currency={currency}
            value={maxPrice}
            onValueChange={setMaxPrice}
            min="0"
            placeholder="Sin límite"
          />
        </label>
        <button className="button primary" type="submit" disabled={loading}>
          Buscar
        </button>
      </form>
      {!appliedRegion && locationNotice && (
        <div className="inventory-location-status" role="status">
          {locationNotice}
        </div>
      )}
      {error && (
        <ErrorNotice retry={() => void reading.retry()}>
          {error}{" "}
          <button
            className="link-button"
            onClick={() => void reading.retry()}
          >
            Reintentar
          </button>
        </ErrorNotice>
      )}
      {result && (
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
      <div className="property-grid">
        {result?.results.map((p) => (
          <PropertyCard key={p.id} property={p} />
        ))}
      </div>
      {result?.next_offset != null && !error && (
        <div className="load-more">
          <button
            className="button secondary"
            disabled={loading}
            onClick={() => void reading.more()}
          >
            {loading ? "Buscando…" : "Ver más propiedades"}
          </button>
        </div>
      )}
    </section>
  );
}
