import type { SearchResult } from "../../shared/lib/api";
import type { InventoryRegion } from "./inventory-regions";

type SearchOrder = { filters: string; region: InventoryRegion | null };
type PageRequest = SearchOrder & { offset: number; through: number; mode: "search" | "append" | "reorder" };

const initial = {
  result: null as SearchResult | null,
  appliedRegion: null as InventoryRegion | null,
  error: "",
  loading: true,
};

function unique(rows: SearchResult["results"]) {
  return [...new Map(rows.map((row) => [row.id, row])).values()];
}

export class InventoryReading {
  private state = initial;
  private listeners = new Set<() => void>();
  private generation = 0;
  private appliedOrder: SearchOrder = { filters: "", region: null };
  private lastOffset = 0;
  private pending: PageRequest | null = null;

  constructor(private readonly fetchPage: (query: string, offset: number) => Promise<SearchResult>) {}

  snapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  private update(state: Partial<typeof initial>) {
    this.state = { ...this.state, ...state };
    this.listeners.forEach((listener) => listener());
  }

  search = (filters: string, requestedRegion: InventoryRegion | null = null, repeat = false) => {
    const params = new URLSearchParams(filters);
    const region = params.has("municipality") || params.has("state") || params.has("metropolis") ? null : requestedRegion;
    const current = this.pending ?? (this.state.result ? this.appliedOrder : null);
    if (!repeat && current?.filters === filters && current.region === region) return;
    const reorder = this.state.result !== null && this.appliedOrder.filters === filters && this.appliedOrder.region !== region;
    return this.read({ filters, region, offset: 0, through: reorder ? this.lastOffset : 0, mode: reorder ? "reorder" : "search" });
  };

  more = async () => {
    const offset = this.state.result?.next_offset;
    if (this.state.loading || this.state.error || offset == null) return;
    await this.read({ ...this.appliedOrder, offset, through: offset, mode: "append" });
  };

  retry = async () => {
    if (this.state.loading || !this.pending) return;
    await this.read(this.pending);
  };

  private async read(request: PageRequest) {
    const generation = ++this.generation;
    this.pending = request;
    this.update({ loading: true, error: "" });
    try {
      const { result, offset } = await this.loadPages(request, generation);
      if (generation !== this.generation) return;
      const previous = request.mode === "append" ? this.state.result?.results ?? [] : [];
      this.pending = null;
      this.lastOffset = offset;
      this.appliedOrder = { filters: request.filters, region: request.region };
      this.update({
        result: { ...result, results: unique([...previous, ...result.results]) },
        appliedRegion: request.region,
        loading: false,
      });
    } catch (error) {
      if (generation !== this.generation) return;
      this.update({
        ...(request.mode === "search" ? { result: null, appliedRegion: null } : {}),
        error: error instanceof Error ? error.message : "No pudimos consultar el inventario.",
        loading: false,
      });
    }
  }

  refresh = async () => {
    if (this.pending || !this.state.result) return;
    const { appliedOrder, lastOffset, generation } = this;
    const { result, offset } = await this.loadPages({ ...appliedOrder, offset: 0, through: lastOffset }, generation);
    if (generation === this.generation) {
      this.lastOffset = offset;
      this.update({ result });
    }
  };

  private async loadPages({ filters, region, offset, through }: SearchOrder & { offset: number; through: number }, generation: number) {
    const params = new URLSearchParams(filters);
    if (region) params.set("priority_region", region);
    const query = params.toString();
    let page = await this.fetchPage(query, offset);
    const results = [...page.results];
    while (generation === this.generation && page.next_offset !== null && page.next_offset <= through) {
      offset = page.next_offset;
      page = await this.fetchPage(query, offset);
      results.push(...page.results);
    }
    return { result: { ...page, results: unique(results) }, offset };
  }
}
