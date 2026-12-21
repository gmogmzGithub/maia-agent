import Link from "next/link";
import Header from "@/shared/components/Header";
import PropertyCard from "@/shared/components/PropertyCard";
import { searchPublicInventory } from "@/main-website/lib/public-inventory";

export const metadata = { title: "Casas en Zapopan" };

export default async function ZapopanHouses({
  searchParams,
}: {
  searchParams: Promise<{ offset?: string | string[] }>;
}) {
  const { offset: rawOffset } = await searchParams;
  const candidate = typeof rawOffset === "string" && /^\d+$/.test(rawOffset) ? Number(rawOffset) : 0;
  const offset = candidate <= 10000 ? candidate : 0;
  const result = await searchPublicInventory(new URLSearchParams({
    kind: "house",
    municipality: "Zapopan",
    offset: String(offset),
  }));
  return (
    <>
      <Header />
      <main className="detail-main">
        <h1>Casas en Zapopan</h1>
        {result.results.length ? (
          <div className="property-grid">
            {result.results.map(property => <PropertyCard key={property.id} property={property} />)}
          </div>
        ) : <p>No hay casas disponibles en esta página.</p>}
        {(offset > 0 || result.next_offset != null) && (
          <nav className="load-more" aria-label="Páginas de casas en Zapopan">
            {offset > 0 && <Link href={`?offset=${Math.max(0, offset - 3)}`}>Página anterior</Link>}
            {result.next_offset != null && result.next_offset <= 10000 && (
              <Link href={`?offset=${result.next_offset}`}>Página siguiente</Link>
            )}
          </nav>
        )}
      </main>
    </>
  );
}
