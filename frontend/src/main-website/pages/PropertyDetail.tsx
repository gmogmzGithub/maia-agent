"use client";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";

import Link from "next/link";
import { use, useState } from "react";
import PropertyExtras from "@/main-website/components/PropertyExtras";
import Header from "@/shared/components/Header";
import { PropertyPhoto } from "@/shared/components/PropertyCard";
import { api, ApiError, labels, money, type Property } from "@/shared/lib/api";

export default function Detail({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const [property, setProperty] = useState<Property | null>(null);
  const [error, setError] = useState("");
  const liveState = useLiveRefresh(async () => {
    try { setProperty(await api<Property>(`/properties/${id}`)); setError(""); }
    catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setProperty(null); setError("Esta propiedad ya no está disponible.");
      } else throw error;
    }
  });
  return (
    <>
      <Header />
      <main className="detail-main"><LiveStatus state={liveState} />
        <Link className="text-link" href="/#inventario">
          ← Volver a propiedades
        </Link>
        {error ? (
          <p className="notice" role="status">{error}</p>
        ) : !property ? (
          <p>Cargando propiedad…</p>
        ) : (
          <>
            <div className="detail-heading">
              <div>
                <p className="eyebrow">
                  {labels[property.kind]} · {property.reference}
                </p>
                <h1>{property.title}</h1>
                <p>
                  {property.neighborhood}, {property.municipality}
                </p>
              </div>
              <div className="detail-price">
                {money(property.price, property.currency || "MXN")}
                <span>
                  {property.price !== null ? property.currency : ""}
                  {property.price !== null && property.operation === "rent" ? " / mes" : ""} ·{" "}
                  {property.is_presale
                    ? "Preventa"
                    : labels[property.operation]}
                </span>
              </div>
            </div>
            <PropertyPhoto property={property} />
            <div className="detail-columns">
              <section>
                <div className="detail-specs">
                  {[
                    ["Recámaras", property.bedrooms],
                    ["Baños", property.bathrooms],
                    ["Estacionamientos", property.parking],
                    [
                      "Superficie",
                      property.area_m2 ? `${property.area_m2} m²` : null,
                    ],
                  ].map(([label, value]) => (
                    <div key={String(label)}>
                      <span>{label}</span>
                      <strong>{value ?? "Por confirmar"}</strong>
                    </div>
                  ))}
                </div>
                <h2>Sobre este lugar</h2>
                <p className="description-text">
                  {property.description ||
                    "Consulta los detalles de esta propiedad con la inmobiliaria."}
                </p>
                {property.public_address && (
                  <>
                    <h2>Ubicación publicada</h2>
                    <p>{property.public_address}</p>
                  </>
                )}
                <h2>Características</h2>
                <dl className="amenities">
                  {["furnished", "accepts_pets", "near_schools"].map((key) => {
                    const value =
                      property[
                        key as "furnished" | "accepts_pets" | "near_schools"
                      ];
                    return (
                      <div key={key}>
                        <dt>{labels[key]}</dt>
                        <dd>
                          {value == null
                            ? "Por confirmar"
                            : value
                              ? "Sí"
                              : "No"}
                        </dd>
                      </div>
                    );
                  })}
                </dl>
                <PropertyExtras property={property} />
              </section>
              <aside className="detail-contact">
                <span className="eyebrow">Tu búsqueda continúa</span>
                <h2>¿Este lugar se parece a lo que buscas?</h2>
                <p>
                  Cuéntale a Maia qué te interesa o qué te gustaría cambiar.
                </p>
                <a
                  href={`/?propiedad=${property.id}#conversacion`}
                  className="button primary"
                >
                  Me interesa esta propiedad ↗
                </a>
              </aside>
            </div>
            {property.photos.length > 1 && (
              <div className="photo-gallery">
                {property.photos.slice(1).map((src, i) => (
                  <img
                    key={src}
                    src={src}
                    alt={`${property.title}, fotografía ${i + 2}`}
                  />
                ))}
              </div>
            )}
          </>
        )}
      </main>
    </>
  );
}
