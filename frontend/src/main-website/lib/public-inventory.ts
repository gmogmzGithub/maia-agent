import type { Property, SearchResult } from "@/shared/lib/api";
import { ApiError } from "@/shared/lib/api-errors";
import { readPublicProperty } from "./public-property";

function catalog(path: string) {
  const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  return fetch(`${backend}/api${path}`, { cache: "no-store" });
}

export async function searchPublicInventory(query: URLSearchParams): Promise<SearchResult> {
  const response = await catalog(`/properties?${query}`);
  if (!response.ok) throw new Error(`Consulta del inventario: HTTP ${response.status}`);
  return response.json();
}

export function findPublicProperty(id: string): Promise<Property | null> {
  return readPublicProperty(id, async (path) => {
    const response = await catalog(path);
    if (!response.ok) throw new ApiError(`Consulta de la ficha: HTTP ${response.status}`, response.status);
    return response.json();
  });
}
