"use client";
import type { Capture } from "@/shared/lib/capture";
export default function OwnerPendingActions({ rows, onOpen }: { rows: Capture[]; onOpen: (row: Capture) => void }) {
  const pending = rows.filter(row => row.status === "approved");
  if (!pending.length) return null;
  return <section className="owner-pending-actions" aria-labelledby="owner-pending-title">
    <span className="owner-pending-icon" aria-hidden="true">!</span>
    <div><p className="eyebrow">Necesitamos tu aceptación</p><h2 id="owner-pending-title">{pending.length === 1 ? "Tu propiedad fue aprobada" : `Tienes ${pending.length} acuerdos por revisar`}</h2>
      <p>Revisa y acepta la exclusividad para que el equipo pueda publicar {pending.length === 1 ? "tu propiedad" : "tus propiedades"}. Cada acuerdo se acepta por separado.</p>
      <div className="owner-pending-links">{pending.map(row => <button key={row.id} className="button primary" onClick={() => onOpen(row)}>Revisar acuerdo{pending.length > 1 ? ` · ${String(row.data.title || "Inmueble")}` : ""} ↗</button>)}</div>
    </div>
  </section>;
}
