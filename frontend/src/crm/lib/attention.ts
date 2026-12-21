import type { PendingTask } from "@/crm/components/PendingWork";
export type Attention = {
  pending: PendingTask[];
  inventory: number[]; captures: string[]; prospects: string[]; prospect_ids: number[];
  advisors: number[]; appointments: string[]; easybroker: string[]; connection_warnings: number;
};
export const sections = [
  { id: "pending", label: "Pendientes", icon: "◉", description: "Qué sigue, quién lo atiende y desde cuándo espera.", reason: "Acciones vigentes, sin duplicar avisos." },
  { id: "inventory", label: "Inventario", icon: "⌂", description: "Las propiedades que comercializamos, su publicación e historial.", reason: "Captaciones con exclusividad y requisitos vigentes, listas para publicar." },
  { id: "captures", label: "Solicitudes de captación", icon: "▤", description: "Del primer envío del propietario a la revisión y la exclusividad.", reason: "Solicitudes recibidas y peticiones del propietario pendientes de resolver." },
  { id: "prospects", label: "Prospectos", icon: "♧", description: "Personas interesadas, conversaciones y próximos pasos.", reason: "Conversaciones que solicitaron atención humana." },
  { id: "appointments", label: "Citas", icon: "▦", description: "Las visitas del equipo, en una sola agenda.", reason: "Citas por revisar o cuyo horario terminó sin registrar el resultado." },
  { id: "advisors", label: "Asesores", icon: "◎", description: "Tu equipo y sus conexiones de calendario y notificaciones.", reason: "Autorizaciones de Google pendientes de confirmar en tu sesión." },
  { id: "analytics", label: "Analítica", icon: "▥", description: "Consultas, tiempos y resultados de la atención.", reason: "" },
  { id: "easybroker", label: "EasyBroker", icon: "⇄", description: "Cuentas conectadas e inmuebles importados para revisión.", reason: "Fichas importadas que requieren revisión humana." },
] as const;
