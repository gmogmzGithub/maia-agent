const storageKey = "maia.inventory.filters.v1";

type InventoryFilterSession = {
  query: string;
  operation: string;
  kind: string;
  currency: string;
  maxPrice: string;
  location: { key: string; text: string; refinement: string };
  showRefinement: boolean;
};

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
