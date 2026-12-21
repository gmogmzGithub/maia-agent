"use client";

import { useEffect, useState } from "react";

import { api } from "@/shared/lib/api";

type Metric = {
  period: string;
  advisor_id: number | null;
  channel: string;
  participant: string;
  metric: string;
  count: number;
  total_seconds: number;
  duration_bands: Record<string, number>;
};

type Summary = {
  metrics: Metric[];
  pending_since: string | null;
  archive_pending_since: string | null;
};

type Entry = {
  id: number;
  conversation_id: string;
  created_at: string;
  channel: string;
  author: string;
  topics: string[];
};

const formatDate = (date: string) => new Date(date).toLocaleString("es-MX");
const label = (text: string) => text.replaceAll("_", " ").replaceAll(":", " · ");

export default function ConversationAnalytics({ administrator }: { administrator: boolean }) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [archive, setArchive] = useState<{ messages: Entry[]; topics: string[] } | null>(null);
  const [thread, setThread] = useState("");
  const [selected, setSelected] = useState<Entry | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [topics, setTopics] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const load = () => api<Summary>("/crm/analytics/metrics").then(setSummary).catch(
    () => setError("No pudimos cargar las métricas.")
  );

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 30_000);
    return () => clearInterval(timer);
  }, []);

  async function browse(conversation = "", before?: number) {
    const query = new URLSearchParams();
    if (conversation) query.set("conversation_id", conversation);
    if (before) query.set("before", String(before));
    try {
      setError("");
      setSelected(null);
      setText(null);
      setThread(conversation);
      setArchive(await api(`/crm/analytics/archive?${query}`));
    } catch {
      setError("No pudimos consultar el archivo.");
    }
  }

  async function read(entry: Entry) {
    setError("");
    setSaved(false);
    setSelected(entry);
    setText(null);
    setTopics(entry.topics);
    try {
      setText((await api<{ text: string }>(`/crm/analytics/archive/${entry.id}`)).text);
    } catch {
      setError("No pudimos leer el mensaje.");
    }
  }

  async function save() {
    if (!selected) return;
    try {
      await api(`/crm/analytics/archive/${selected.id}/topics`, {
        method: "PUT",
        body: JSON.stringify({ topics }),
      });
      setArchive(current => current && ({
        ...current,
        messages: current.messages.map(entry => entry.id === selected.id ? { ...entry, topics } : entry),
      }));
      setSaved(true);
      void load();
    } catch {
      setError("No pudimos guardar los temas.");
    }
  }

  return (
    <section className="crm-panel">
      {error && <p role="alert">{error}</p>}
      {summary?.pending_since && <p>Pendiente de analizar desde {formatDate(summary.pending_since)}.</p>}
      {administrator && summary?.archive_pending_since && <p>Pendiente de archivar desde {formatDate(summary.archive_pending_since)}.</p>}
      {summary && summary.metrics.length === 0 && <p>Aún no hay métricas.</p>}
      {!!summary?.metrics.length && (
        <div style={{ overflowX: "auto" }}>
          <table>
            <caption>Métricas de atención por mes</caption>
            <thead>
              <tr><th>Mes</th><th>Participante</th><th>Canal</th><th>Asesor</th><th>Métrica</th><th>Total</th><th>Espera media</th></tr>
            </thead>
            <tbody>
              {summary.metrics.map(row => (
                <tr key={[row.period, row.advisor_id, row.channel, row.participant, row.metric].join("/")}>
                  <td>{row.period.slice(0, 7)}</td><td>{label(row.participant)}</td>
                  <td>{row.channel === "website" ? "Web" : row.channel || "CRM"}</td>
                  <td>{row.advisor_id ?? "Sin asignar"}</td><td>{label(row.metric)}</td><td>{row.count}</td>
                  <td>{Object.keys(row.duration_bands).length ? `${Math.round(row.total_seconds / row.count)} s` : "·"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {administrator && (
        <section aria-labelledby="conversation-archive">
          <h2 id="conversation-archive">Archivo de conversaciones</h2>
          <button type="button" className="button" onClick={() => void browse()}>Ver mensajes recientes</button>
          {archive && (
            <>
              {archive.messages.length === 0 && <p>No hay mensajes en esta vista.</p>}
              {archive.messages.length > 0 && <ul>
                {archive.messages.map(entry => (
                  <li key={entry.id}>
                    <button type="button" className="link-button" onClick={() => void read(entry)}>
                      {formatDate(entry.created_at)} · {label(entry.author)} · {entry.channel === "website" ? "Web" : entry.channel}
                    </button>{" "}
                    {!thread && <button type="button" className="link-button"
                      onClick={() => void browse(entry.conversation_id)}>Ver hilo</button>}
                  </li>
                ))}
              </ul>}
              {archive.messages.length === 50 && (
                <button type="button" className="link-button"
                  onClick={() => void browse(thread, archive.messages[49].id)}>Mensajes anteriores</button>
              )}
              {selected && text !== null && (
                <article>
                  <h3>Mensaje del {formatDate(selected.created_at)}</h3>
                  <p style={{ whiteSpace: "pre-wrap" }}>{text}</p>
                  {selected.author === "persona" && <fieldset>
                    <legend>Temas de la consulta</legend>
                    {archive.topics.map(topic => (
                      <label key={topic}>
                        <input type="checkbox" checked={topics.includes(topic)} onChange={event => {
                          setSaved(false);
                          setTopics(current => event.target.checked ? [...current, topic] : current.filter(item => item !== topic));
                        }} />
                        {label(topic)}{" "}
                      </label>
                    ))}
                    <button type="button" className="button" disabled={!topics.length}
                      onClick={() => void save()}>Guardar temas</button>
                    {saved && <p role="status">Temas guardados.</p>}
                  </fieldset>}
                </article>
              )}
            </>
          )}
        </section>
      )}
    </section>
  );
}
