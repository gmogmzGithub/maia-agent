import type { Capture } from "@/shared/lib/capture";
const labels: Record<string,string> = {
  pending: "pendiente de envío", sending: "enviando", sent: "aceptado por el proveedor",
  delivered: "entregado", read: "leído", uncertain: "envío sin confirmar",
  simulated: "simulado para esta prueba; no se envió", blocked: "no disponible",
  failed: "no se pudo enviar", stored: "guardado localmente; no entregado", delayed: "entrega demorada",
  bounced: "no entregado", complained: "bloqueado", suppressed: "bloqueado", superseded: "aviso anterior omitido",
};
export default function OwnerNoticeStatus({ notices, notice = "approval" }: { notices?: Capture["owner_notices"]; notice?: string }) {
  const visible = notices?.filter(row => row.notice === notice);
  if (!visible?.length) return null;
  return <span className="owner-notice-status">{visible.map(row => <span key={row.channel}>{row.channel === "whatsapp" ? "WhatsApp" : "Correo"}: {labels[row.status] || "por comprobar"}.</span>)}</span>;
}
