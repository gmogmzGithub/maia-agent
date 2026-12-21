"use client";
import { SiteAnchor } from "@/shared/components/SiteLink";
import { useState } from "react";
import { api } from "@/shared/lib/api";
export type PendingTask = { id: string; title: string; action: string; responsible: string; since: string | null; href: string; priority: number; reason: string; notification_id?: number; can_retry?: boolean; visit_offer_message?: number; conversation_id?: string; property_id?: number };
export function waitingSince(value: string | null) {
  if (!value) return "Antigüedad no disponible";
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  if (minutes < 1) return "Ahora";
  if (minutes < 60) return `Hace ${minutes} min`;
  if (minutes < 1440) return `Hace ${Math.floor(minutes / 60)} h`;
  return `Hace ${Math.floor(minutes / 1440)} días`;
}
export default function PendingWork({ items, available }: { items: PendingTask[]; available: boolean }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [outcomes, setOutcomes] = useState<Record<string,string>>({});
  const [reviewing, setReviewing] = useState<string | null>(null);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  async function retry(id: number) {
    setBusy(id); setError(""); setFeedback("");
    try {
      await api(`/crm/notifications/${id}/retry`, { method: "POST" });
      setFeedback("Reintento programado. El resultado se actualizará automáticamente.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No pudimos programar el reintento.");
    } finally { setBusy(null); }
  }
  return <section className="pending-work" aria-label="Pendientes operativos">
    <p>Primero los bloqueos, después las citas próximas y las acciones listas para avanzar. Cada pendiente permanece hasta resolver su acción.</p>
    {!available ? <p role="status">No pudimos actualizar los pendientes. Reconectando…</p> : !items.length ? <div className="empty-state"><h2>Sin pendientes por atender.</h2><p>Los nuevos pendientes aparecerán automáticamente.</p></div> : null}
    {error && <p role="alert">{error}</p>}
    {feedback && <p role="status">{feedback}</p>}
    <div className="pending-grid">{items.map(item => <article className={`pending-card priority-${item.priority}`} key={item.id}>
      <span className="pending-kind">{["Requiere atención", "Próxima cita", "Lista para avanzar"][item.priority]}</span>
      <h2>{item.title}</h2><p>{item.reason}</p>
      <p className="pending-meta">Responsable: <strong>{item.responsible}</strong><br/><time dateTime={item.since || undefined} title={item.since ? new Date(item.since).toLocaleString("es-MX") : undefined}>{item.priority === 1 && item.since ? new Date(item.since).toLocaleString("es-MX") : waitingSince(item.since)}</time></p>
      <SiteAnchor className="button primary" href={item.href}>{({review:"Revisar solicitud", publish:"Resolver publicación", attend:"Atender", visit:"Ver cita", visit_result:"Registrar resultado", notification:"Revisar aviso", team_notification:"Revisar aviso al equipo", assignment:"Resolver asignación"} as Record<string,string>)[item.action] || "Resolver pendiente"} ↗</SiteAnchor>
      {item.action === "unconfirmed_visit" && <><label>Resultado de la revisión<input maxLength={500} value={outcomes[item.id] ?? ""}
        onChange={e => setOutcomes({ ...outcomes, [item.id]: e.target.value })} /></label><button className="button secondary" disabled={reviewing !== null || !outcomes[item.id]?.trim()}
        onClick={async () => {
          setReviewing(item.id); setError(""); setFeedback("");
          try {
            const result = await api<{ reviewed: boolean }>(`/crm/conversations/${item.conversation_id}/review-visit`, { method: "POST",
              body: JSON.stringify({ message_id: item.visit_offer_message, property_id: item.property_id, outcome: outcomes[item.id] }) });
            setFeedback(result.reviewed ? "Revisión registrada." : "El pendiente cambió. Consulta la versión actual.");
          } catch (e) {
            setError(e instanceof Error ? e.message : "No pudimos registrar la revisión.");
          } finally { setReviewing(null); }
        }}>Marcar visita como revisada</button></>}
      {item.notification_id && item.can_retry && <button className="button secondary" disabled={busy !== null} onClick={() => void retry(item.notification_id!)}>{busy === item.notification_id ? "Programando…" : "Reintentar aviso"}</button>}
    </article>)}</div>
  </section>;
}
