import type { Visit } from "../../shared/lib/booking";
export const zone = "America/Mexico_City";
export type CalendarView = "month" | "week" | "day";
const parts = (value: string | Date) => Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
  timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
}).formatToParts(new Date(value)).map(part => [part.type, part.value]));
export function dayKey(value: string | Date) { const p = parts(value); return `${p.year}-${p.month}-${p.day}`; }
export function addDays(day: string, count: number) { const d = new Date(day + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + count); return d.toISOString().slice(0, 10); }
export function weekStart(day: string) { return addDays(day, -(new Date(day + "T12:00:00Z").getUTCDay() + 6) % 7); }
export function periodDays(day: string, view: CalendarView) {
  const start = view === "month" ? weekStart(day.slice(0, 7) + "-01") : view === "week" ? weekStart(day) : day;
  return Array.from({ length: view === "month" ? 42 : view === "week" ? 7 : 1 }, (_, i) => addDays(start, i));
}
export function shiftPeriod(day: string, view: CalendarView, direction: number) {
  if (view !== "month") return addDays(day, direction * (view === "week" ? 7 : 1));
  const d = new Date(day.slice(0, 7) + "-01T12:00:00Z"); d.setUTCMonth(d.getUTCMonth() + direction);
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
  d.setUTCDate(Math.min(Number(day.slice(8)), last)); return d.toISOString().slice(0, 10);
}
export function needsAttention(visit: Visit, now = Date.now()) {
  return visit.status === "review" || (visit.status === "confirmed" && Date.parse(visit.end) <= now);
}
function minutes(value: string) { const p = parts(value); return Number(p.hour) * 60 + Number(p.minute); }
export function daySegments(visits: Visit[], day: string) {
  const rows = visits.flatMap(visit => {
    const first = dayKey(visit.start), last = dayKey(visit.end);
    if (day < first || day > last) return [];
    const start = day === first ? minutes(visit.start) : 0;
    const end = day === last ? minutes(visit.end) : 1440;
    return end > start ? [{ visit, start, end, column: 0, columns: 1 }] : [];
  }).sort((a, b) => a.start - b.start || b.end - a.end);
  let group: typeof rows = [], groupEnd = -1;
  const finish = () => {
    const ends: number[] = [];
    for (const row of group) {
      let col = ends.findIndex(end => end <= row.start);
      if (col < 0) col = ends.length;
      ends[col] = row.end; row.column = col;
    }
    for (const row of group) row.columns = ends.length;
  };
  for (const row of rows) {
    if (row.start >= groupEnd) { finish(); group = []; groupEnd = -1; }
    group.push(row); groupEnd = Math.max(groupEnd, row.end);
  }
  finish(); return rows;
}
export function calendarLabel(day: string, options: Intl.DateTimeFormatOptions) {
  return new Intl.DateTimeFormat("es-MX", { timeZone: "UTC", ...options }).format(new Date(day + "T12:00:00Z"));
}
