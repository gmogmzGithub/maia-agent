import type { Property } from "../../shared/lib/api";
import { ApiError } from "../../shared/lib/api-errors";

export async function readPublicProperty(
  id: string | number,
  request: (path: string) => Promise<Property>,
): Promise<Property | null> {
  if (!/^[1-9]\d*$/.test(String(id))) return null;
  try {
    return await request(`/properties/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
