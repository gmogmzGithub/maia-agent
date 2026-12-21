"use client";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";

import Link, { SiteAnchor } from "@/shared/components/SiteLink";
import { useState } from "react";
import PropertyExtras from "@/main-website/components/PropertyExtras";
import PropertyGallery from "@/main-website/components/PropertyGallery";
import PropertyLocation from "@/main-website/components/PropertyLocation";
import { publicLocationKey } from "@/main-website/lib/public-property-location";
import Header from "@/shared/components/Header";
import { api, ApiError, labels, money, type Property } from "@/shared/lib/api";
import "@/main-website/styles/property-detail.css";

const nextPlace: Record<Property["kind"], string> = {
  house: "tu próxima casa",
  apartment: "tu próximo depa",
  warehouse: "tu próxima bodega",
  condominium: "tu próximo hogar",
  mixed_house: "tu próximo espacio",
  duplex: "tu próximo dúplex",
  building: "tu próximo edificio",
  orchard: "tu próxima huerta",
  urban_income: "tu próxima inversión",
  retail: "tu próximo local",
  mall_retail: "tu próximo local",
  industrial: "tu próxima nave industrial",
  office: "tu próxima oficina",
  country_house: "tu próxima quinta",
  ranch: "tu próximo rancho",
  land: "tu próximo terreno",
  commercial_land: "tu próximo terreno comercial",
  industrial_land: "tu próximo terreno industrial",
  villa: "tu próxima villa",
};

export default function Detail({ initialProperty }: { initialProperty: Property }) {
  const id = initialProperty.id;
  const [property, setProperty] = useState<Property | null>(initialProperty);
  const liveState = useLiveRefresh(async () => {
    try { setProperty(await api<Property>(`/properties/${id}`)); }
    catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setProperty(null);
      } else throw error;
    }
  });
  const operation = property?.is_presale ? "presale" : property?.operation;
  const isUsd = property?.currency === "USD";
  return (
    <>
      <Header />
      <main className="detail-main property-editorial">
        <div className="detail-toolbar">
          <Link className="text-link" href="/#inventario">
            ← Volver a propiedades
          </Link>
          <LiveStatus state={liveState} />
        </div>
        {!property ? (
          <p className="notice" role="status">Esta propiedad ya no está disponible.</p>
        ) : (
          <>
            <div className="property-editorial-hero">
              <PropertyGallery property={property} />
              <section className="property-overview" aria-label="Resumen del inmueble">
                <p className="property-overview-classification">
                  <span className="property-overview-kind">{labels[property.kind]}</span>
                  <span className="property-overview-operation" data-operation={operation}>
                    {operation === "presale" ? "En preventa" : operation === "rent" ? "En renta" : "En venta"}
                  </span>
                </p>
                <h1>{property.title}</h1>
                <p className="property-overview-location">
                  {[property.neighborhood, property.municipality].filter(Boolean).join(", ")}
                </p>
                <p className="property-overview-price">
                  {money(property.price, property.currency || "MXN", isUsd ? "narrowSymbol" : "symbol")}
                  {property.price !== null && (isUsd || property.operation === "rent") && (
                    <span className="property-overview-price-details">
                      {isUsd && <span className="property-overview-currency">USD</span>}
                      {property.operation === "rent" && <span>/ mes</span>}
                    </span>
                  )}
                </p>
                <SiteAnchor
                  href={`/?propiedad=${property.id}#conversacion`}
                  className="button primary"
                >
                  Me interesa esta propiedad ↗
                </SiteAnchor>
              </section>
            </div>
            <dl className="property-facts" aria-label="Datos del inmueble">
              {[
                ["Recámaras", property.bedrooms],
                ["Baños", property.bathrooms],
                ["Estacionamientos", property.parking],
                ["Superficie", property.area_m2 ? `${property.area_m2} m²` : null],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd data-unknown={value == null}>{value ?? "Por confirmar"}</dd>
                </div>
              ))}
            </dl>
            <div className="property-story">
              <section>
                <h2>Sobre {nextPlace[property.kind] ?? "tu próximo espacio"}</h2>
                <p className="description-text">
                  {property.description ||
                    "Consulta los detalles de esta propiedad con la inmobiliaria."}
                </p>
              </section>
              <section className="property-features">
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
              </section>
            </div>
            <PropertyLocation key={publicLocationKey(property)} property={property} />
            <div className="property-materials">
              <PropertyExtras property={property} />
            </div>
          </>
        )}
      </main>
    </>
  );
}
