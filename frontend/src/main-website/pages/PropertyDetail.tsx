"use client";
import { sitePath } from "@/shared/lib/site-routes";
import { propertyInterestHref, websiteView } from "@/shared/lib/website-navigation";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import LiveStatus from "@/shared/components/LiveStatus";

import Link, { SiteAnchor } from "@/shared/components/SiteLink";
import { useEffect, useState } from "react";
import { conversationStorageKey } from "@/main-website/conversation/storage";
import PropertyExtras from "@/main-website/components/PropertyExtras";
import PropertyGallery from "@/main-website/components/PropertyGallery";
import PropertyLocation from "@/main-website/components/PropertyLocation";
import { publicLocationKey } from "@/main-website/lib/public-property-location";
import Header from "@/shared/components/Header";
import { publicOfferFacts, publicOfferOperation, publicOfferPrice } from "@/shared/lib/public-offer";
import { readPublicProperty } from "@/main-website/lib/public-property";
import { api, labels, type Property } from "@/shared/lib/api";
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
  const [property, setProperty] = useState<Property | null>(initialProperty);
  const liveState = useLiveRefresh(async () => {
    setProperty(await readPublicProperty(initialProperty.id, api<Property>));
  });
  useEffect(() => {
    const conversation = localStorage.getItem(conversationStorageKey);
    if (!conversation) return;
    void api(`/conversations/${encodeURIComponent(conversation)}/property-views/${initialProperty.id}`, {
      method: "POST",
      body: JSON.stringify({ event_id: crypto.randomUUID() }),
    }).catch(() => {});
  }, [initialProperty.id]);
  const operation = property && publicOfferOperation(property);
  const price = property && publicOfferPrice(property, "detail");
  return (
    <>
      <Header />
      <main className="detail-main property-editorial">
        <div className="detail-toolbar">
          <Link className="text-link" href={`${sitePath.home}${websiteView.inventory}`}>
            ← Volver a propiedades
          </Link>
          <LiveStatus state={liveState} />
        </div>
        {!property || !operation || !price ? (
          <p className="notice" role="status">Esta propiedad ya no está disponible.</p>
        ) : (
          <>
            <div className="property-editorial-hero">
              <PropertyGallery property={property} />
              <section className="property-overview" aria-label="Resumen del inmueble">
                <p className="property-overview-classification">
                  <span className="property-overview-kind">{labels[property.kind]}</span>
                  <span className="property-overview-operation" data-operation={operation.kind}>
                    {operation.description}
                  </span>
                </p>
                <h1>{property.title}</h1>
                <p className="property-overview-location">
                  {[property.neighborhood, property.municipality].filter(Boolean).join(", ")}
                </p>
                <p className="property-overview-price">
                  {price.amount}
                  {(price.currency || price.monthly) && (
                    <span className="property-overview-price-details">
                      {price.currency && <span className="property-overview-currency">{price.currency}</span>}
                      {price.monthly && <span>/ mes</span>}
                    </span>
                  )}
                </p>
                <SiteAnchor
                  href={propertyInterestHref(property.id)}
                  className="button primary"
                >
                  Me interesa esta propiedad ↗
                </SiteAnchor>
              </section>
            </div>
            <dl className="property-facts" aria-label="Datos del inmueble">
              {publicOfferFacts(property).map(({ key, label, value, unit }) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd data-unknown={value === null}>{value === null ? "Por confirmar" : `${value}${unit}`}</dd>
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
