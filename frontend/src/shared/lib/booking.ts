export type Visit = {
  id: string;
  property_id: number;
  property_title: string;
  advisor: string;
  start: string;
  end: string;
  status: string;
  operation_status: string;
  operation_error: string;
  prospect_id?: number;
  conversation_id?: string;
  observed?: {
    status?: string;
    summary?: string;
    location?: string;
    start?: { dateTime?: string; date?: string };
    end?: { dateTime?: string; date?: string };
  };
};
export type VisitProposal = {
  id: string;
  action: string;
  property_title: string;
  advisor: string;
  start: string;
  end: string;
};
export type VisitWindow = { day: number; start: string; end: string };
export type VisitRules = { duration: number; windows: VisitWindow[] };
export const visitLabels: Record<string, string> = {
  pending: "Pendiente de confirmar",
  confirmed: "Confirmada",
  cancelled: "Cancelada",
  done: "Realizada",
  no_show: "No asistió",
  review: "Requiere revisión",
  failed: "Sin confirmar",
  queued: "En espera",
  running: "Procesando",
  verifying: "Verificando con Google",
  completed: "Completada",
  resolved: "Resuelta",
  create: "Agendar visita",
  move: "Reprogramar visita",
  cancel: "Cancelar visita",
  accept: "Aceptar el cambio de Google",
  restore: "Restablecer desde el CRM",
};
export const visitTimeZone = "America/Mexico_City";

export function isVisitOperationPending(status: Visit["operation_status"]) {
  return status === "queued" || status === "running" || status === "verifying";
}

const visitDateTime = new Intl.DateTimeFormat("es-MX", {
  timeZone: visitTimeZone,
  dateStyle: "medium",
  timeStyle: "short",
});

const visitClockTime = new Intl.DateTimeFormat("es-MX", {
  timeZone: visitTimeZone,
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function visitTime(value: string) {
  return visitDateTime.format(new Date(value));
}

export function visitClock(value: string) {
  return visitClockTime.format(new Date(value));
}
