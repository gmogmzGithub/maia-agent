"use client";

import { useState } from "react";
import type { Owner } from "@/shared/lib/capture";
import PhoneVerification from "./PhoneVerification";

export default function OwnerPhone({
  owner,
  onAccount,
  review = false,
  compact = false,
}: {
  owner: Owner;
  onAccount: (owner: Owner) => void;
  review?: boolean;
  compact?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [phone, setPhone] = useState(owner.phone);
  const [password, setPassword] = useState("");
  return <section id="owner-phone" className={`owner-account${compact && !editing ? " owner-phone-compact" : ""}`} aria-labelledby="owner-phone-title" tabIndex={-1}>
    {review ? (
      <h3 id="owner-phone-title" className="owner-phone-review-title">
        {!owner.phone_verified && (
          <img src="/whatsapp.svg" alt="" width={22} height={22} />
        )}
        {owner.phone_verified ? "Tu celular" : "Verifica tu celular para enviar tu propiedad a revisión"}
      </h3>
    ) : <h2 id="owner-phone-title">Tu celular</h2>}
    {owner.phone_verified ? (
      <p role="status">{owner.phone}{owner.phone_verification_simulated ? ", verificación simulada para pruebas." : ", verificado."}</p>
    ) : (
      <p>{review ? "Puedes guardar el borrador y verificar tu celular más tarde."
        : `${owner.phone}, pendiente de verificar antes de enviar a revisión. Puedes guardar borradores.`}</p>
    )}
    <button type="button" className="link-button" onClick={() => {
      setEditing(!editing); setPhone(owner.phone); setPassword("");
    }}>{editing ? "Cancelar cambio" : "Cambiar número"}</button>
    {editing && <>
      <label>Nuevo celular<input type="tel" autoComplete="tel" maxLength={40} value={phone} onChange={e => setPhone(e.target.value)} /></label>
      <label>Confirma tu contraseña<input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></label>
    </>}
    {(editing || !owner.phone_verified) && <PhoneVerification
      subjectId={owner.email} phone={phone} purpose="owner" password={password}
      onVerified={account => { if (account) onAccount(account); setEditing(false); setPassword(""); }} />}
  </section>;
}
