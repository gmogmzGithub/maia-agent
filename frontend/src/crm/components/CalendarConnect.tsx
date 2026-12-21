"use client";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import { useBrowserHandoff } from "@/shared/components/BrowserHandoff";
import { sitePath } from "@/shared/lib/site-routes";
import ErrorNotice from "@/shared/components/ErrorFeedback";
import { useEffect, useState } from "react";
import { api } from "@/shared/lib/api";

type Connection = {
  configured: boolean;
  connected: boolean;
  email: string;
  pending?: { id: string; email: string } | null;
};
export default function CalendarConnect({ advisorId, active = true }: { advisorId: number; active?: boolean }) {
  const [value, setValue] = useState<Connection | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const openInBrowser = useBrowserHandoff();
  const path = `/crm/advisors/${advisorId}/calendar`;
  async function load() {
    setValue(await api<Connection>(path));
  }
  useEffect(() => {
    void load().catch(() =>
      setError("No pudimos consultar la conexión de Google."),
    );
  }, [advisorId]);
  async function act(action: string, payload = {}) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ url?: string }>(`${path}/${action}`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (result.url) window.location.assign(result.url);
      else await load();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "No pudimos actualizar la conexión.",
      );
    } finally {
      setBusy(false);
    }
  }
  useLiveRefresh(load, active && !busy);
  const pending = value?.pending;
  const status = value?.connected
    ? value.email
    : pending
      ? "Autorizado por Google, falta confirmar"
      : "Sin conexión";
  return (
    <div className="calendar-connection">
      <p>Google Calendar: {status}</p>
      {pending && (
        <div className="notice">
          <p>Confirma el calendario principal de <strong>{pending.email}</strong> para este asesor.</p>
          <button
            type="button"
            className="button primary"
            disabled={busy}
            onClick={() => void act("confirm", { authorization_id: pending.id })}
          >
            Confirmar cuenta del asesor
          </button>
        </div>
      )}
      {value?.configured === false ? (
        <p>Google Calendar todavía no está configurado en la plataforma.</p>
      ) : (
        <button
          type="button"
          className="link-button"
          disabled={busy || !value}
          onClick={() => { if (!openInBrowser(`${sitePath.crm}?section=advisors`)) void act("connect"); }}
        >
          {pending
            ? "Elegir otra cuenta de Google"
            : value?.connected
              ? "Reconectar Google Calendar"
              : "Conectar Google Calendar"}
        </button>
      )}
      {value?.connected && (
        <button
          type="button"
          className="link-button"
          disabled={busy}
          onClick={() => void act("disconnect")}
        >
          Desconectar
        </button>
      )}
      {error && (
        <ErrorNotice>
          {error}
        </ErrorNotice>
      )}
    </div>
  );
}
