import type { Property } from "../../shared/lib/api";
import { publicAreaPoint } from "./public-area-points";

export type PublicPoint = {
  latitude?: number;
  longitude?: number;
  approximate?: boolean;
  expires_at?: string;
};

export function publicLocationKey(property: Property) {
  const { id, public_revision, public_location, neighborhood, municipality, state } = property;
  return JSON.stringify([id, public_revision, public_location?.lookup, public_location?.approximate, neighborhood, municipality, state]);
}

export function publicPropertyLocation(property: Property, resolved: PublicPoint | null) {
  const area = [property.neighborhood, property.municipality, property.state]
    .map((part) => part.trim())
    .filter(Boolean)
    .join(", ");
  const published = property.public_location;
  const current = resolved && (!resolved.expires_at || Date.parse(resolved.expires_at) > Date.now());
  const authorized = current && (
    resolved.approximate === true || (resolved.approximate === false && published?.approximate === false)
  );
  const point = published?.lookup ? (authorized ? resolved : null) : published;
  if (typeof point?.latitude === "number" && typeof point.longitude === "number") {
    return {
      kind: point.approximate === false ? "exact" : "approximate",
      area,
      query: `${point.latitude},${point.longitude}`,
      reference: null,
    } as const;
  }
  const reference = publicAreaPoint(property);
  if (reference) {
    return { kind: "approximate", area, query: reference.coordinates, reference } as const;
  }
  return area ? { kind: "area", area, query: `${area}, México`, reference: null } as const : null;
}
