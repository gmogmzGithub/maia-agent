"use client";

import { useEffect, useState } from "react";
import { api, type Property } from "@/shared/lib/api";
import { publicPropertyLocation, type PublicPoint } from "@/main-website/lib/public-property-location";

export default function PropertyLocation({ property }: { property: Property }) {
  const published = property.public_location;
  const lookup = Boolean(published?.lookup);
  const [resolved, setResolved] = useState<PublicPoint | null>(null);

  useEffect(() => {
    if (!lookup) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const read = async () => {
      try {
        const { location } = await api<{ location: PublicPoint | null }>(`/location/properties/${property.id}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (!location) return;
        const lifetime = location.expires_at ? Date.parse(location.expires_at) - Date.now() : 60_000;
        if (!(lifetime > 0)) return;
        setResolved(location);
        timer = window.setTimeout(() => {
          setResolved(null);
          void read();
        }, Math.min(lifetime, 2_147_483_647));
      } catch {
        // The public area is available while the lookup is unavailable.
      }
    };
    void read();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [property.id, lookup]);

  const location = publicPropertyLocation(property, resolved);
  if (!location) return null;
  const { kind, area, query, reference } = location;
  const mapsUrl = `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query })}`;

  return (
    <section className="property-location" aria-labelledby="property-location-title">
      <header className="property-location-header">
        <div>
          <h2 id="property-location-title">Ubicación y alrededores</h2>
          {area && <p>{area}</p>}
        </div>
        <div className="property-location-links">
          <a
            className="text-link"
            href={mapsUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            Abrir en Google Maps ↗
          </a>
          {reference && (
            <small className="property-location-credit">
              © <a href="https://www.geonames.org/">GeoNames</a> · <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>
            </small>
          )}
        </div>
      </header>
      <div className="property-location-map">
        <iframe
          className="property-location-embed"
          title={kind === "exact" ? "Mapa con el pin del inmueble" : area ? `Mapa de la zona de ${area}` : "Mapa de la zona del inmueble"}
          src={`https://maps.google.com/maps?${new URLSearchParams({ q: query, hl: "es", output: "embed" })}`}
          loading="lazy"
          referrerPolicy="strict-origin-when-cross-origin"
          allowFullScreen
        />
      </div>
      {kind === "area" && <p className="property-location-note">El mapa muestra la zona del inmueble.</p>}
      {kind === "approximate" && (
        <p className="property-location-note">
          El{" "}
          <svg className="property-location-pin" viewBox="0 0 16 16" aria-hidden="true">
            <path fill="currentColor" fillRule="evenodd" d="M8 0a6 6 0 0 0-6 6c0 4 6 10 6 10s6-6 6-10a6 6 0 0 0-6-6Zm0 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4Z" />
          </svg>
          <span className="sr-only">pin</span>{" "}
          marca una ubicación aproximada{reference?.municipality ? ` en ${property.municipality}` : ""}.
        </p>
      )}
    </section>
  );
}
