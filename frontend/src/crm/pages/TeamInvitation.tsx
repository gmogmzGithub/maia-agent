"use client";
import { sitePath } from "@/shared/lib/site-routes";
import { useEffect, useState } from "react";
import { api, session } from "@/shared/lib/api";
import { useSiteHref } from "@/shared/components/SiteLink";
import Header from "@/shared/components/Header";
export default function TeamInvitation() {
  const siteHref = useSiteHref();
  const [token, setToken] = useState("");
  const [invitation, setInvitation] = useState<{name:string;email:string}|null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get("token") || "";
    setToken(value);
    void session().then(() => api<{name:string;email:string}>(`/team/invitation?token=${encodeURIComponent(value)}`)).then(setInvitation).catch(() => setError("El enlace venció o ya fue utilizado. Solicita otra invitación al administrador."));
  }, []);
  return <><Header/><main><section className="login-panel"><p className="eyebrow">Acceso al equipo</p><h1>Tu espacio en Maia.</h1>
    {invitation && <form onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError("");
      const form = new FormData(event.currentTarget);
      try { await api("/team/invitation", {method:"POST", body:JSON.stringify({token,password:form.get("password")})}); window.location.assign(siteHref(`${sitePath.crm}?section=pending`)); }
      catch(error) { setError(error instanceof Error ? error.message : "No pudimos activar el acceso."); }
      finally { setBusy(false); }
    }}><p>{invitation.name} · {invitation.email}</p><label>Contraseña<input name="password" type="password" autoComplete="current-password" required minLength={8}/></label><p>Si ya tienes cuenta en Maia, usa tu contraseña actual. Si es tu primera cuenta, elige una contraseña.</p><button className="button primary" disabled={busy}>{busy ? "Activando…" : "Activar mi acceso"}</button></form>}
    {error && <p role="alert">{error}</p>}
  </section></main></>;
}
