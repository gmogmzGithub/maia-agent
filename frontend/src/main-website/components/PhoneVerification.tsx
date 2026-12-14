"use client";

import { useEffect, useRef, useState } from "react";
import { api, type Conversation } from "@/shared/lib/api";
import type { Owner } from "@/shared/lib/capture";
import ErrorNotice from "@/shared/components/ErrorFeedback";

type Challenge = { id: string; status: string; expires_at: string; resend_at: string; simulated?: boolean; development_code?: string };

type VerificationProps = {
  phone: string;
  purpose: "owner" | "contact";
  subjectId?: string;
  conversationId?: string;
  password?: string;
  name?: string;
  followup?: boolean;
  onVerified: (account?: Owner, conversation?: Conversation) => Promise<void> | void;
};

export default function PhoneVerification(props: VerificationProps) {
  // Identity changes reset all challenge state and invalidate pending requests.
  const identity = JSON.stringify([props.purpose, props.subjectId, props.conversationId, props.phone]);
  return <VerificationSession key={identity} {...props} />;
}

function VerificationSession({ phone, purpose, conversationId, password, name, followup, onVerified }: VerificationProps) {
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [simulated, setSimulated] = useState(false);
  const [now, setNow] = useState(Date.now());
  const active = useRef(true);
  const inFlight = useRef(false);
  const revision = useRef(0);
  useEffect(() => {
    let live = true;
    active.current = true;
    const version = revision.current;
    void api<Challenge>("/phone-verification", {
      method: "POST", body: JSON.stringify({ action: "status", purpose, phone, conversation_id: conversationId }),
    }).then(value => {
      if (live && revision.current === version) {
        setSimulated(value.simulated === true);
        if (value.id) setChallenge(value);
      }
    }).catch(() => { /* A failed read must not prevent requesting a new code. */ });
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => { live = false; active.current = false; clearInterval(timer); };
  }, [phone, purpose, conversationId]);
  const request = async (action: "start" | "confirm") => {
    if (inFlight.current) return;
    revision.current++;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api<Challenge & { account?: Owner; conversation?: Conversation }>("/phone-verification", {
        method: "POST",
        body: JSON.stringify({ action, purpose, phone, password,
          conversation_id: conversationId, id: challenge?.id, code, name, whatsapp_followup: followup }),
      });
      if (!active.current) return;
      if (action === "start") { setChallenge(result); setSimulated(result.simulated === true); setCode(""); }
      else await onVerified(result.account, result.conversation);
    } catch (e) {
      if (active.current) setError(e instanceof Error ? e.message : "No pudimos verificar el número.");
    } finally {
      inFlight.current = false;
      if (active.current) setBusy(false);
    }
  };
  const expired = !!challenge && now >= Date.parse(challenge.expires_at);
  const wait = challenge ? Math.max(0, Math.ceil((Date.parse(challenge.resend_at) - now) / 1000)) : 0;
  return <section className="phone-verification" aria-label="Verificar celular">
    <p>{simulated ? `Prueba local para ${phone}. No enviaremos mensajes por WhatsApp ni comprobaremos la posesión del celular.`
      : `Te enviaremos un código por WhatsApp a ${phone}. Escribe el código aquí; vence en cinco minutos.`}</p>
    {challenge && <>
      <p role="status">{expired ? "El código venció. Solicita otro."
        : challenge.simulated ? "Código simulado para probar el formulario. Vence en cinco minutos."
        : challenge.status === "sent" ? "WhatsApp aceptó el envío. Revisa tus mensajes."
        : challenge.status === "failed" ? "WhatsApp rechazó el envío. Puedes solicitar otro cuando termine la espera."
        : "No pudimos confirmar el envío. Si recibes el código, puedes usarlo aquí."}</p>
      {challenge.development_code && !expired && <p>Código de prueba: <output aria-label="Código de prueba">{challenge.development_code}</output></p>}
      <label>Código de seis dígitos
        <input inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={6}
          onKeyDown={event => {
            if (event.key === "Enter") {
              event.preventDefault();
              if (!busy && !expired && code.length === 6 && challenge.status !== "failed") void request("confirm");
            }
          }}
          onChange={e => setCode(e.target.value.replace(/\D/g, ""))} disabled={busy || expired} />
      </label>
      <button type="button" className="button primary"
        disabled={busy || expired || challenge.status === "failed" || code.length !== 6}
        onClick={() => void request("confirm")}>Verificar celular</button>
    </>}
    <button type="button" className="button secondary" disabled={busy || wait > 0 || !phone.trim()}
      onClick={() => void request("start")}>
      {busy ? "Un momento…" : wait ? `Solicitar otro en ${wait} s` : challenge ? "Solicitar otro código" : simulated ? "Generar código de prueba" : "Recibir código por WhatsApp"}
    </button>
    {error && <ErrorNotice>{error}</ErrorNotice>}
  </section>;
}
