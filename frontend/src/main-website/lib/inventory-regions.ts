export const inventoryRegionLabels = {
  guadalajara: "Zona Metropolitana de Guadalajara",
  monterrey: "Monterrey",
  merida: "Zona Metropolitana de Mérida",
} as const;

export type InventoryRegion = keyof typeof inventoryRegionLabels;

function inRing(longitude: number, latitude: number, ring: number[][]) {
  let inside = false;
  for (let index = 1; index < ring.length; index++) {
    const [x1, y1] = ring[index - 1];
    const [x2, y2] = ring[index];
    if ((y1 > latitude) !== (y2 > latitude) &&
        longitude < x1 + (x2 - x1) * (latitude - y1) / (y2 - y1)) {
      inside = !inside;
    }
  }
  return inside;
}

export async function regionForLocation({ latitude, longitude }: GeolocationCoordinates) {
  const { regions } = await import("./inventory-region-boundaries.json");
  for (const region of ["guadalajara", "monterrey", "merida"] as const) {
    if (regions[region].some(([exterior, ...holes]) =>
      inRing(longitude, latitude, exterior) &&
      holes.every((hole) => !inRing(longitude, latitude, hole)),
    )) return region;
  }
  return null;
}
