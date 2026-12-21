"use client";
import type { Property } from "@/shared/lib/api";
import PropertyVideo from "@/shared/components/PropertyVideo";
import "@/shared/styles/property-amenities.css";

export default function PropertyExtras({ property }: { property: Property }) {
  const details = property.details || {};
  const list = (key: string) =>
    Array.isArray(details[key])
      ? (details[key] as unknown[]).filter(
          (x): x is string => typeof x === "string",
        )
      : [];
  const links = (key: string) =>
    list(key).filter(
      (x) => x.startsWith("https://") || x.startsWith("/api/capture/assets/"),
    );
  const storedVideo = typeof details.capture_video === "string" &&
    /^\/api\/capture\/videos\/[0-9a-f-]{36}$/.test(details.capture_video)
    ? details.capture_video : null;
  const videoLinks = links("videos");
  return (
    <>
      <dl className="amenities">
        {[
          ["land_m2", "Superficie total (m²)"],
          ["half_bathrooms", "Medios baños"],
          ["condition", "Conservación"],
          ["age_years", "Años de antigüedad"],
          ["maintenance", `Mantenimiento (${property.currency || "MXN"})`],
          ["storage_rooms", "Bodegas"],
          ["elevators", "Elevadores"],
          ["floors", "Niveles construidos"],
        ]
          .filter(([key]) => details[key] != null && details[key] !== "")
          .map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{String(details[key])}</dd>
            </div>
          ))}
      </dl>
      {!!list("amenities").length && (
        <>
          <h2>Comodidades</h2>
          <div className="property-amenities">
            {list("amenities").map((x) => (
              <span key={x}>✓ {x}</span>
            ))}
          </div>
        </>
      )}
      {[
        ["plans", "Planos"],
        ["tours", "Recorridos 360°"],
      ].map(
        ([key, label]) =>
          links(key).length > 0 && (
            <section key={key}>
              <h2>{label}</h2>
              {links(key).map((url, i) => (
                <p key={url}>
                  <a
                    className="text-link"
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {label} {i + 1} ↗
                  </a>
                </p>
              ))}
            </section>
          ),
      )}
      {(storedVideo || videoLinks.length > 0) && (
        <section>
          <h2>{videoLinks.length > 1 ? "Videos" : "Video"}</h2>
          <PropertyVideo url={storedVideo} links={videoLinks} />
        </section>
      )}
    </>
  );
}
