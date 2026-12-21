import { labels, money, type Property } from "./api";

const factLabels = {
  bedrooms: { label: "Recámaras", short: "rec." },
  bathrooms: { label: "Baños", short: "baños" },
  parking: { label: "Estacionamientos", short: "estac." },
  area_m2: { label: "Superficie", short: "m²" },
} as const;

type Fact = keyof typeof factLabels;
type PublicOffer = Pick<Property, Fact | "is_presale" | "operation" | "price" | "currency">;

export function publicOfferOperation({ is_presale, operation }: Pick<PublicOffer, "is_presale" | "operation">) {
  const kind = is_presale ? "presale" : operation;
  return {
    kind,
    badge: kind === "presale" ? "Preventa" : labels[kind],
    description: kind === "presale" ? "En preventa" : kind === "rent" ? "En renta" : "En venta",
  };
}

export function publicOfferPrice({ price, currency, operation }: Pick<PublicOffer, "price" | "currency" | "operation">, view: "card" | "detail") {
  const showCurrency = price !== null && (view === "card" || currency === "USD");
  return {
    amount: money(price, currency || "MXN", view === "detail" && currency === "USD" ? "narrowSymbol" : "symbol"),
    currency: showCurrency ? currency : null,
    monthly: price !== null && operation === "rent",
  };
}

export function publicOfferFacts(property: Pick<PublicOffer, Fact>) {
  return (Object.keys(factLabels) as Fact[]).map(key => ({
    key,
    ...factLabels[key],
    value: property[key] ?? null,
    unit: key === "area_m2" ? " m²" : "",
  }));
}
