import { exactLocation, mexicoCity, municipalityKey, type LocationOption } from "./inventory-locations";

const storageKey = "maia.inventory.filters.v1";

export type InventoryFilterSession = {
  query: string;
  operation: string;
  kind: string;
  currency: string;
  maxPrice: string;
  location: { key: string; text: string; refinement: string };
  showRefinement: boolean;
};

export const initialInventoryFilters: InventoryFilterSession = {
  query: "",
  operation: "",
  kind: "",
  currency: "MXN",
  maxPrice: "",
  location: { key: "", text: "", refinement: "" },
  showRefinement: false,
};

export function selectInventoryLocation(
  filters: InventoryFilterSession,
  option: Pick<LocationOption, "key" | "label">,
): InventoryFilterSession {
  return { ...filters, location: { key: option.key, text: option.label, refinement: "" }, showRefinement: false };
}

export function applyInventoryFilters(
  filters: InventoryFilterSession,
  locations: LocationOption[],
): InventoryFilterSession | null {
  const selected = locations.find(({ key }) => key === filters.location.key);
  const place = selected ?? exactLocation(locations, filters.location.text);
  if (filters.location.text.trim() && !place) return null;

  const params = new URLSearchParams();
  const { operation, kind, currency, maxPrice } = filters;
  for (const [key, value] of Object.entries({ operation, kind, currency, max_price: maxPrice })) {
    if (value.trim()) params.set(key, value);
  }
  if (place) {
    for (const key of [place.key, filters.location.refinement]) {
      for (const [name, value] of new URLSearchParams(key)) params.set(name, value);
    }
  }
  if (operation === "presale") {
    params.set("operation", "sale");
    params.set("is_presale", "true");
  }
  return {
    ...(place && !selected ? selectInventoryLocation(filters, place) : filters),
    query: params.toString(),
  };
}

export function reconcileInventoryTypes(filters: InventoryFilterSession, kinds: ReadonlySet<string>): InventoryFilterSession {
  const params = new URLSearchParams(filters.query);
  const appliedKind = params.get("kind");
  if (appliedKind && !kinds.has(appliedKind)) params.delete("kind");
  const kind = kinds.has(filters.kind) ? filters.kind : "";
  const query = params.toString();
  return kind === filters.kind && query === filters.query ? filters : { ...filters, kind, query };
}

export function reconcileInventoryLocations(
  filters: InventoryFilterSession,
  locations: LocationOption[],
): InventoryFilterSession {
  const keys = new Set(locations.map(({ key }) => key));
  const params = new URLSearchParams(filters.query);
  const city = params.get("municipality");
  const state = params.get("state");
  const metropolis = params.get("metropolis");
  if (city && !keys.has(municipalityKey({ municipality: city, state: state ?? "" }))) {
    params.delete("municipality");
    if (state !== mexicoCity || metropolis) params.delete("state");
  }
  if (metropolis && !keys.has(new URLSearchParams({ metropolis }).toString())) {
    params.delete("metropolis");
    params.delete("municipality");
    params.delete("state");
  }
  if (!params.has("municipality") && state === mexicoCity &&
      !keys.has(new URLSearchParams({ state }).toString())) {
    params.delete("state");
  }

  const query = params.toString();
  const { location } = filters;
  if (location.key && !keys.has(location.key)) {
    return { ...filters, location: initialInventoryFilters.location, query };
  }
  if (location.refinement && !keys.has(location.refinement)) {
    return { ...filters, location: { ...location, refinement: "" }, query };
  }
  return query === filters.query ? filters : { ...filters, query };
}

export function readInventoryFilterSession(): InventoryFilterSession | null {
  try {
    const raw = window.sessionStorage.getItem(storageKey);
    if (!raw) return null;
    const saved: Partial<InventoryFilterSession> | null = JSON.parse(raw);
    if (
      !saved ||
      !saved.location ||
      typeof saved.showRefinement !== "boolean" ||
      ![
        saved.query, saved.operation, saved.kind, saved.currency, saved.maxPrice,
        saved.location.key, saved.location.text, saved.location.refinement,
      ].every((value) => typeof value === "string")
    ) return null;
    return saved as InventoryFilterSession;
  } catch {
    return null;
  }
}

export function writeInventoryFilterSession(value: InventoryFilterSession) {
  try {
    window.sessionStorage.setItem(storageKey, JSON.stringify(value));
  } catch {
    // The filters remain usable when browser storage is unavailable.
  }
}
