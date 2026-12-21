"use client";
import { SiteAnchor } from "@/shared/components/SiteLink";
import ErrorNotice from "@/shared/components/ErrorFeedback";

import { useEffect, useRef, useState } from "react";
import { api, labels, money, type ManagedProperty } from "@/shared/lib/api";
import "@/crm/styles/inventory.css";

const emptyFilters = {
  query: "",
  publication: "",
  operation: "",
  kind: "",
  municipality: "",
};
const normalize = (value: string) =>
  value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

export default function PropertyInventory({
  properties,
  canManage = () => true,
  onEdit,
  onOutcome,
  onChange,
  readyIds = [],
  readyAvailable = true,
  attentionOnly = false,
}: {
  properties: ManagedProperty[];
  canManage?: (property: ManagedProperty) => boolean;
  readyIds?: number[];
  readyAvailable?: boolean;
  attentionOnly?: boolean;
  onEdit: (property: ManagedProperty) => void;
  onOutcome?: (
    property: ManagedProperty,
    mode: "complete" | "withdraw" | "history",
  ) => void;
  onChange: (property: ManagedProperty) => void;
}) {
  const [linkedId, setLinkedId] = useState<number | null>(null);
  useEffect(() => { const value = new URLSearchParams(window.location.search).get("inventory"); if (value) setLinkedId(Number(value)); }, []);
  const [filters, setFilters] = useState(emptyFilters);
  const searchInput = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState<ManagedProperty | null>(null);
  const [readyOnly, setReadyOnly] = useState(false);
  const [result, setResult] = useState("");
  const words = normalize(filters.query).trim().split(/\s+/).filter(Boolean);
  const visible = properties.filter((p) => {
    const text = normalize(
      [
        p.title,
        p.reference,
        p.neighborhood,
        p.municipality,
        p.public_address,
      ].join(" "),
    );
    return (
      (!linkedId || linkedId === p.id) &&
      (!(attentionOnly || readyOnly) || readyIds.includes(p.id)) &&
      words.every((word) => text.includes(word)) &&
      (!filters.publication ||
        p.published === (filters.publication === "published")) &&
      (!filters.operation || p.operation === filters.operation) &&
      (!filters.kind || p.kind === filters.kind) &&
      (!filters.municipality || p.municipality === filters.municipality)
    );
  });
  const activeFilters = !!linkedId || readyOnly || Object.values(filters).some(Boolean);

  async function publish(property: ManagedProperty) {
    setPending(property.id);
    setError("");
    setResult("");
    try {
      const saved = await api<ManagedProperty>(
        `/crm/properties/${property.id}/publication`,
        {
          method: "PATCH",
          body: JSON.stringify({ published: !property.published }),
        },
      );
      onChange(saved);
      setResult(
        `${saved.title}: ${saved.published ? "publicada" : "despublicada"}.`,
      );
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "No pudimos cambiar la publicación.",
      );
    } finally {
      setPending(null);
    }
  }

  return (
    <section aria-label="Inventario de propiedades">
      <div className="inventory-filter-summary"><p>Publicar una ficha la hace visible en el catálogo.</p><button className="button secondary" aria-pressed={readyOnly} disabled={!readyAvailable} onClick={() => setReadyOnly(!readyOnly)}>Listas para publicar · {readyAvailable ? readyIds.length : "…"}</button></div>
      <div className="inventory-filters">
        <label className="inventory-query">
          Buscar propiedad
          <input
            ref={searchInput}
            type="search"
            value={filters.query}
            placeholder="Nombre, referencia, colonia o dirección"
            onChange={(e) => setFilters({ ...filters, query: e.target.value })}
          />
        </label>
        {(
          [
            [
              "publication",
              "Publicación",
              [
                ["published", "Publicadas"],
                ["unpublished", "No publicadas"],
              ],
            ],
            [
              "operation",
              "Operación",
              [
                ["rent", "Renta"],
                ["sale", "Venta"],
              ],
            ],
            [
              "kind",
              "Tipo",
              [...new Set(properties.map((p) => p.kind))].map((key) => [
                key,
                labels[key] || key,
              ]),
            ],
            [
              "municipality",
              "Municipio",
              [...new Set(properties.map((p) => p.municipality))]
                .sort()
                .map((name) => [name, name]),
            ],
          ] as const
        ).map(([field, label, options]) => (
          <label key={field}>
            {label}
            <select
              value={filters[field]}
              onChange={(e) =>
                setFilters({ ...filters, [field]: e.target.value })
              }
            >
              <option value="">Todas las opciones</option>
              {options.map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <div className="inventory-filter-summary">
        <p role="status">
          {visible.length} de {properties.length} propiedades
        </p>
        {activeFilters && (
          <button
            className="link-button"
            onClick={() => {
              setFilters(emptyFilters);
              setLinkedId(null);
              setReadyOnly(false);
              searchInput.current?.focus();
            }}
          >
            Limpiar filtros
          </button>
        )}
      </div>
      {confirmation && <div className="crm-attention-context"><p>¿{confirmation.published ? "Despublicar" : "Publicar"} <strong>{confirmation.title}</strong>?{confirmation.published ? " Las citas existentes se conservan." : " Será visible en el catálogo público."}</p><button className="button primary" onClick={() => { const property = confirmation; setConfirmation(null); void publish(property); }}>Confirmar</button><button className="link-button" onClick={() => setConfirmation(null)}>Cancelar</button></div>}
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {result && (
        <p className="inventory-action-result" role="status">
          {result}
        </p>
      )}
      {visible.length ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Propiedad</th>
                <th>Operación</th>
                <th>Precio</th>
                <th>Estado comercial</th><th>Publicación y origen</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.title}</strong>
                    <small>
                      {p.reference} · {p.neighborhood}, {p.municipality}
                      {p.origin === "easybroker" && " · EasyBroker, última oferta aplicada"}
                    </small>
                  </td>
                  <td data-label="Operación">{labels[p.operation]}</td>
                  <td data-label="Precio">
                    {money(p.price, p.currency || "MXN") +
                      " " +
                      (p.currency || "MXN")}
                    {p.operation === "rent" && <small>por mes</small>}
                  </td>
                  <td data-label="Estado">{({available:"Disponible",sold:"Vendida",rented:"Rentada",withdrawn:"Retirada"} as Record<string,string>)[p.commercial_status] || p.commercial_status}</td>
                  <td data-label="Publicación">
                    <small>{p.origin === "easybroker" ? "EasyBroker" : p.capture_id ? "Captación" : "Alta directa"}</small>
                    <span
                      className={`status-pill ${p.published ? "published" : "draft"}`}
                    >
                      {p.published ? "Publicada" : "No publicada"}
                    </span>

                  </td>
                  <td>
                    {canManage(p) ? <div className="inventory-row-actions">
                      <button
                        className="button secondary"
                        disabled={
                          pending !== null ||
                          p.commercial_status !== "available"
                        }
                        aria-label={`${p.published ? "Despublicar" : "Publicar"} ${p.title}`}
                        onClick={() => setConfirmation(p)}
                      >
                        {pending === p.id
                          ? "Guardando…"
                          : p.published
                            ? "Despublicar"
                            : "Publicar"}
                      </button>
                      {p.capture_id && <SiteAnchor className="link-button" href={`/crm?capture=${p.capture_id}`}>Ver solicitud ↗</SiteAnchor>}
                      <button
                        className="link-button"
                        disabled={pending === p.id}
                        onClick={() => onEdit(p)}
                      >
                        Editar ↗
                      </button>
                      {onOutcome && (
                        <button
                          className="link-button"
                          onClick={() =>
                            onOutcome(
                              p,
                              p.commercial_status === "available"
                                ? "complete"
                                : "history",
                            )
                          }
                        >
                          {p.commercial_status === "available"
                            ? `Marcar ${p.operation === "sale" ? "vendida" : "rentada"}`
                            : "Ver resultado e historial"}
                        </button>
                      )}
                      {onOutcome && p.commercial_status === "available" && (
                        <button
                          className="link-button"
                          onClick={() => onOutcome(p, "withdraw")}
                        >
                          Retirar
                        </button>
                      )}
                      {onOutcome && p.commercial_status === "available" && (
                        <button
                          className="link-button"
                          onClick={() => onOutcome(p, "history")}
                        >
                          Historial
                        </button>
                      )}
                    </div> : <span>Expediente del asesor responsable</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty-state">
          <h2>No hay coincidencias.</h2>
          <p>Cambia o limpia los filtros para ver otras propiedades.</p>
        </div>
      )}
    </section>
  );
}
