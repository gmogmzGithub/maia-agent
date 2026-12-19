import type { Property, SearchResult } from "@/shared/lib/api";

function catalog(path: string) {
  const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  return fetch(`${backend}/api/properties${path}`, { cache: "no-store" });
}

export async function searchPublicInventory(query: URLSearchParams): Promise<SearchResult> {
  const response = await catalog(`?${query}`);
  if (!response.ok) throw new Error(`Consulta del inventario: HTTP ${response.status}`);
  return response.json();
}

export async function findPublicProperty(id: string): Promise<Property | null> {
  if (!/^[1-9]\d*$/.test(id)) return null;
  const response = await catalog(`/${id}`);
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`Consulta de la ficha: HTTP ${response.status}`);
  return response.json();
}
