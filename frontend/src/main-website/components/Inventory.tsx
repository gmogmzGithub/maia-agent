"use client";
import { sitePath } from "@/shared/lib/site-routes";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";
import ErrorNotice from "@/shared/components/ErrorFeedback";
import MoneyInput from "@/shared/components/MoneyInput";

import Link from "@/shared/components/SiteLink";
import { useEffect, useState, useSyncExternalStore, type ComponentProps } from "react";
import InventoryLocation from "@/main-website/components/InventoryLocation";
import { inventoryLocations, locationOrder, type LocationOption, type Municipality } from "@/main-website/lib/inventory-locations";
import {
  applyInventoryFilters, initialInventoryFilters, readInventoryFilterSession,
  reconcileInventoryLocations, reconcileInventoryTypes, selectInventoryLocation,
  writeInventoryFilterSession, type InventoryFilterSession,
} from "@/main-website/lib/inventory-filters";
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

export default function Inventory({ priorityRegion, locationNotice, onInterestLink }: {
  priorityRegion: InventoryRegion | null;
  locationNotice: string;
  onInterestLink: ComponentProps<typeof PropertyCard>["onInterestLink"];
}) {
  const [reading] = useState(() => new InventoryReading(fetchPage));
  const { result, appliedRegion, error, loading } = useSyncExternalStore(reading.subscribe, reading.snapshot, reading.snapshot);
  const [filters, setFilters] = useState(initialInventoryFilters);
  const { query, operation, kind, currency, maxPrice, location, showRefinement } = filters;
  const [propertyTypes, setPropertyTypes] = useState<PropertyType[]>([]);
  const [municipalities, setMunicipalities] = useState<Municipality[]>([]);
  const [invalidLocation, setInvalidLocation] = useState(false);
  const [restored, setRestored] = useState(false);

  useEffect(() => {
    const saved = readInventoryFilterSession();
    if (saved) setFilters(saved);
    setRestored(true);
  }, []);

  useEffect(() => {
    if (restored) void reading.search(query, priorityRegion);
  }, [reading, query, priorityRegion, restored]);
  useEffect(() => {
    if (restored) writeInventoryFilterSession(filters);
  }, [restored, filters]);

  const liveState = useLiveRefresh(reading.refresh, !loading && !error);
  useLiveRefresh(async () => {
    const types = await api<PropertyType[]>("/properties/types");
    const kinds = new Set<string>(types.map(({ kind }) => kind));
    setPropertyTypes(types);
    setFilters((current) => reconcileInventoryTypes(current, kinds));
  }, restored);
  useLiveRefresh(async () => {
    const places = await api<Municipality[]>("/properties/municipalities");
    const options = inventoryLocations(places);
    setMunicipalities(places);
    setFilters((current) => reconcileInventoryLocations(current, options));
  }, restored);

  function editFilters(patch: Partial<Omit<InventoryFilterSession, "query">>) {
    setFilters((current) => ({ ...current, ...patch }));
  }

  const locations = inventoryLocations(municipalities);
  const selectedLocation = locations.find(({ key }) => key === location.key);
  const areaName = selectedLocation?.label === "CDMX" ? "alcaldía" : "municipio";
  const typeOptions = [...propertyTypes]
    .sort((a, b) => locationOrder.compare(a.label, b.label))
    .map(({ kind, label }) => [kind, label] as const);

  function selectLocation(option: LocationOption) {
    setFilters((current) => selectInventoryLocation(current, option));
    setInvalidLocation(false);
  }
  return (
    <section id="inventario" className="inventory-section inventory-editorial">
      <div className="section-heading">
        <div>
          <h2>Explora el inventario</h2><LiveStatus state={liveState} />
        </div>
        <p><Link href={sitePath.catalog}>Casas en Zapopan</Link></p>
      </div>
      <form
        className="filter-bar"
        onSubmit={(e) => {
          e.preventDefault();
          const applied = applyInventoryFilters(filters, locations);
          if (!applied) {
            setInvalidLocation(true);
            return;
          }
          setInvalidLocation(false);
          setFilters(applied);
          if (applied.query === query) void reading.search(query, priorityRegion, true);
        }}
      >
        <FilterSelect label="Operación" name="operation" options={operations} value={operation} onChange={(operation) => editFilters({ operation })} />
        <FilterSelect
          label="Tipo"
          name="kind"
          options={[["", "Todos los tipos"], ...typeOptions]}
          value={kind}
          onChange={(kind) => editFilters({ kind })}
        />
        <div className="inventory-location-filter">
          <InventoryLocation
            options={locations}
            text={location.text}
            selected={location.key}
            invalid={invalidLocation}
            onChange={(text) => {
              editFilters({ location: { key: "", text, refinement: "" }, showRefinement: false });
              setInvalidLocation(false);
            }}
            onSelect={selectLocation}
          />
          {selectedLocation?.areas && (
            <div className="inventory-location-refinement">
              {!showRefinement ? (
                <button className="link-button" type="button" onClick={() => editFilters({ showRefinement: true })}>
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
                  onChange={(refinement) => editFilters({ location: { ...location, refinement } })}
                />
              )}
            </div>
          )}
        </div>
        <FilterSelect label="Moneda" name="currency" options={currencies} value={currency} onChange={(currency) => editFilters({ currency })} />
        <label>
          Presupuesto máximo
          <MoneyInput
            name="max_price"
            currency={currency}
            value={maxPrice}
            onValueChange={(maxPrice) => editFilters({ maxPrice })}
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
        <ErrorNotice recovery={[{ label: "Reintentar", run: reading.retry, disabled: loading }]}>
          {error}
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
          <PropertyCard key={p.id} property={p} variant="editorial" onInterestLink={onInterestLink} />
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
