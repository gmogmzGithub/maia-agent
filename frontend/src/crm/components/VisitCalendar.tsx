"use client";
import { useEffect, useRef, useState } from "react";
import { type Visit, visitLabels } from "@/shared/lib/booking";
import { type CalendarView, addDays, calendarLabel, dayKey, daySegments, needsAttention, periodDays, shiftPeriod } from "@/crm/lib/calendar";

const colors = ["#dcebe2", "#e0e9f3", "#f2e7d7", "#e9e2f1", "#e1edec"];
const clock = (date: string) => new Intl.DateTimeFormat("es-MX", { timeZone: "America/Mexico_City", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(date));
export default function VisitCalendar({ visits, attentionOnly, onSelect }: { visits: Visit[]; attentionOnly: boolean; onSelect: (visit: Visit) => void }) {
  const [view, setView] = useState<CalendarView>("week");
  const [date, setDate] = useState(() => dayKey(new Date()));
  const [advisor, setAdvisor] = useState("");
  const [status, setStatus] = useState("");
  const timeline = useRef<HTMLDivElement>(null);
  useEffect(() => {
    try {
      const stored = localStorage.getItem("maia.calendar.view");
      setView(stored === "month" || stored === "week" || stored === "day" ? stored : window.matchMedia("(max-width: 760px)").matches ? "day" : "week");
      const storedDate = sessionStorage.getItem("maia.calendar.date");
      if (storedDate && /^\d{4}-\d{2}-\d{2}$/.test(storedDate)) setDate(storedDate);
    } catch { /* Storage is optional. */ }
  }, []);
  useEffect(() => { if (timeline.current) timeline.current.scrollTop = 7 * 60; }, [view]);
  const chooseView = (next: CalendarView) => { setView(next); try { localStorage.setItem("maia.calendar.view", next); } catch {} };
  const chooseDate = (next: string) => { if (!next) return; setDate(next); try { sessionStorage.setItem("maia.calendar.date", next); } catch {} };
  const advisors = [...new Set(visits.map(visit => visit.advisor))].sort();
  const visible = visits.filter(visit => (!advisor || visit.advisor === advisor) && (status ? visit.status === status : visit.status !== "cancelled") && (!attentionOnly || needsAttention(visit)));
  const days = periodDays(date, view), today = dayKey(new Date());
  const inPeriod = visible.filter(visit => dayKey(visit.start) <= days.at(-1)! && dayKey(visit.end) >= days[0]);
  return <div className="visit-calendar">
    <div className="calendar-toolbar">
      <div className="calendar-period"><button className="button secondary" onClick={() => chooseDate(today)}>Hoy</button><button className="calendar-arrow" aria-label="Período anterior" onClick={() => chooseDate(shiftPeriod(date, view, -1))}>‹</button><button className="calendar-arrow" aria-label="Período siguiente" onClick={() => chooseDate(shiftPeriod(date, view, 1))}>›</button><h2>{calendarLabel(date, { month: "long", year: "numeric" })}</h2></div>
      <div className="calendar-views" aria-label="Vista del calendario">{([['month','Mes'],['week','Semana'],['day','Día']] as const).map(([id, label]) => <button key={id} aria-pressed={view === id} onClick={() => chooseView(id)}>{label}</button>)}</div>
    </div>
    <div className="calendar-filters"><label>Fecha<input aria-label="Fecha del calendario" type="date" value={date} onChange={e => chooseDate(e.target.value)} /></label><label>Asesor<select value={advisor} onChange={e => setAdvisor(e.target.value)}><option value="">Todos los asesores</option>{advisors.map(name => <option key={name}>{name}</option>)}</select></label><label>Estado<select value={status} onChange={e => setStatus(e.target.value)}><option value="">Todas, excepto canceladas</option>{Object.entries(visitLabels).filter(([key]) => ['pending','confirmed','review','cancelled','done','no_show','failed'].includes(key)).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label><p>Hora de Guadalajara<br/><small>America/Mexico_City</small></p></div>
    <div className="calendar-caption" role="status">{inPeriod.length} citas en este período · {visits.length} registradas{(advisor || status) && <button className="link-button" onClick={() => { setAdvisor(""); setStatus(""); }}>Limpiar filtros</button>}</div>
    {view === "month" ? <div className="calendar-month" aria-label="Calendario mensual">
      {['Lun','Mar','Mié','Jue','Vie','Sáb','Dom'].map(day => <div className="calendar-weekday" key={day}>{day}</div>)}
      {days.map(day => { const segments = daySegments(visible, day); return <div key={day} className={`calendar-month-day ${day.slice(0,7) !== date.slice(0,7) ? 'outside' : ''}`}><button className={`calendar-date ${day === today ? 'today' : ''}`} aria-label={`Ver ${calendarLabel(day,{dateStyle:'full'})}`} onClick={() => {chooseDate(day);chooseView('day');}}>{Number(day.slice(8))}</button>{segments.slice(0,3).map(({visit}) => <button key={visit.id} className="calendar-month-visit" style={{background:colors[advisors.indexOf(visit.advisor)%colors.length]}} onClick={() => onSelect(visit)}><b>{clock(visit.start)}</b> {visit.property_title}<small>{visit.advisor} · {visitLabels[visit.status] || visit.status}</small></button>)}{segments.length > 3 && <button className="link-button" onClick={() => {chooseDate(day);chooseView('day');}}>+{segments.length-3} más</button>}</div>; })}
    </div> : <div className="calendar-time-scroll" ref={timeline}>
      <div className="calendar-time-grid" style={{gridTemplateColumns:`48px repeat(${days.length}, minmax(110px, 1fr))`}}>
        <div className="calendar-time-heading" />{days.map(day => <div key={day} className="calendar-time-heading"><span>{calendarLabel(day,{weekday:'short'})}</span><b className={day === today ? 'today' : ''}>{Number(day.slice(8))}</b></div>)}
        <div className="calendar-hours">{Array.from({length:24},(_,i)=><span key={i} style={{top:i*60}}>{String(i).padStart(2,'0')}:00</span>)}</div>
        {days.map(day => { const segments = daySegments(visible,day); return <div className="calendar-day-track" key={day}>{!segments.length && <span className="calendar-no-visits">Sin citas</span>}{segments.map(({visit,start,end,column,columns}) => <button key={visit.id} className={`calendar-event status-${visit.status}`} style={{top:start, height:Math.max(14,end-start),left:`calc(${column/columns*100}% + 2px)`,width:`calc(${100/columns}% - 4px)`,background:colors[advisors.indexOf(visit.advisor)%colors.length]}} onClick={()=>onSelect(visit)} aria-label={`${clock(visit.start)} ${visit.property_title}, ${visit.advisor}, ${visitLabels[visit.status]}`}><b>{clock(visit.start)}–{clock(visit.end)}</b><strong>{visit.property_title}</strong><span>{visit.advisor}</span><small>{visit.status === 'review' ? '⚠ ' : visit.status === 'confirmed' ? '✓ ' : '◷ '}{visitLabels[visit.status] || visit.status}{['queued','running','verifying'].includes(visit.operation_status) ? ' · '+visitLabels[visit.operation_status] : ''}</small></button>)}</div>;})}
      </div>
    </div>}
    {!inPeriod.length && <p className="calendar-empty">Sin citas para estas fechas{advisor || status ? ' y filtros' : ''}. <button className="link-button" onClick={() => { const next = visible.slice().sort((a,b)=>a.start.localeCompare(b.start))[0]; if(next) chooseDate(dayKey(next.start)); }}>Ver primera cita registrada</button></p>}
  </div>;
}
