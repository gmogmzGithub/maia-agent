import type { components } from "@/shared/lib/api-schema";

export type Municipality = components["schemas"]["PublicMunicipality"];

export type LocationOption = {
  key: string;
  label: string;
  detail: string;
  terms: string[];
  areas?: LocationOption[];
};

export const mexicoCity = "Ciudad de México";
const mexicoCityMetropolis = "Zona metropolitana de la Ciudad de México";
export const locationOrder = new Intl.Collator("es-MX");

export function locationTextKey(value: string) {
  return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLocaleLowerCase("es-MX").trim();
}

export function municipalityKey({ municipality, state }: Pick<Municipality, "municipality" | "state">) {
  return new URLSearchParams({ municipality, state }).toString();
}

export function inventoryLocations(places: Municipality[]) {
  const cities = new Map<string, LocationOption>();
  const municipalities = places.map((place): LocationOption => {
    const municipality = {
      key: municipalityKey(place),
      label: place.municipality,
      detail: place.state || "Estado sin indicar",
      terms: [place.municipality, place.state],
    };
    const isMexicoCity = place.state === mexicoCity;
    const metropolis = isMexicoCity ? mexicoCityMetropolis : place.metropolis;
    if (!metropolis || (!isMexicoCity && metropolis === mexicoCityMetropolis) || metropolis.startsWith("Metrópoli municipal")) {
      return municipality;
    }
    const key = isMexicoCity
      ? new URLSearchParams({ state: mexicoCity }).toString()
      : new URLSearchParams({ metropolis }).toString();
    let area = cities.get(key);
    if (!area) {
      const label = isMexicoCity
        ? "CDMX"
        : metropolis.replace(/^(Zona metropolitana|Zona conurbada|Metrópoli municipal) de /, "");
      area = {
        key,
        label,
        detail: isMexicoCity ? "Ciudad de México" : metropolis,
        terms: isMexicoCity ? ["CDMX", mexicoCity] : [label, metropolis],
        areas: [municipality],
      };
      cities.set(key, area);
    } else {
      area.areas?.push(municipality);
    }
    return municipality;
  });
  const byName = (left: LocationOption, right: LocationOption) => locationOrder.compare(left.label, right.label);
  return [...Array.from(cities.values()).sort(byName), ...municipalities.sort(byName)];
}

export function locationSuggestions(options: LocationOption[], text: string) {
  const term = locationTextKey(text);
  const centralMunicipalities = new Set(options.flatMap((option) =>
    option.areas?.filter(({ label }) => label === option.label).map(({ key }) => key) ?? [],
  ));
  return options.filter((option) => !centralMunicipalities.has(option.key)
    && (!term || option.terms.some((value) => locationTextKey(value).includes(term))))
    .sort((a, b) => Number(locationTextKey(b.label) === term) - Number(locationTextKey(a.label) === term));
}

export function exactLocation(options: LocationOption[], text: string) {
  const term = locationTextKey(text);
  const matches = options.filter((option) =>
    locationTextKey(option.label) === term || (option.areas && option.terms.some((value) => locationTextKey(value) === term)),
  );
  return matches.find((option) => option.areas) ?? (matches.length === 1 ? matches[0] : undefined);
}
