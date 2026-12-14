"use client";

import { useState } from "react";
import PropertyVideo from "@/shared/components/PropertyVideo";
import type { Capture } from "@/shared/lib/capture";

export default function CaptureVideo({
  video, links, canUpload, busy, saveLink, upload, cancel,
}: {
  video: Capture["video"];
  links: string[];
  canUpload: boolean;
  busy: boolean;
  saveLink(link: string): void;
  upload(file: File): void;
  cancel(): void;
}) {
  const [link, setLink] = useState(links[0] || "");
  const [fileError, setFileError] = useState("");
  const processing = video?.state === "uploading" || video?.state === "pending";
  return (
    <section className="capture-video" aria-labelledby="capture-video-title">
      <h3 id="capture-video-title">Video (opcional)</h3>
      <PropertyVideo url={video?.url} links={links} />
      {links.length > 1 && (
        <label>
          Elegir un enlace anterior
          <select value={links.includes(link) ? link : ""} onChange={(event) => setLink(event.currentTarget.value)}>
            <option value="">Selecciona un enlace</option>
            {Array.from(new Set(links)).map((value, index) => (
              <option key={value} value={value}>Video {index + 1}</option>
            ))}
          </select>
        </label>
      )}
      {processing && (
        <p role="status">
          {video.state === "uploading" ? "Subiendo el video…" : "Comprimiendo el video…"}
          {" "}Puedes seguir llenando el formulario.
        </p>
      )}
      {video?.error && <p role="alert">{video.error}</p>}
      <label>
        Enlace del video
        <input
          type="text" inputMode="url" value={link} placeholder="https://…"
          onChange={(event) => setLink(event.currentTarget.value)} maxLength={2000}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            if (!busy && link.trim()) saveLink(link.trim());
          }}
        />
      </label>
      <div className="capture-video-actions">
        <button type="button" className="button secondary" disabled={busy || !link.trim()}
          onClick={() => saveLink(link.trim())}>
          Guardar enlace
        </button>
        {(video?.url || links.length > 0) && (
          <button type="button" className="button secondary" disabled={busy || processing}
            onClick={() => saveLink("")}>
            Quitar video
          </button>
        )}
        {processing && (
          <button type="button" className="button secondary" disabled={busy} onClick={cancel}>
            Cancelar carga
          </button>
        )}
      </div>
      {canUpload && (
        <label>
          Subir video
          <input type="file" accept=".mp4,.mov,.webm" disabled={busy || processing}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              if (!file) return;
              if (!/\.(mp4|mov|webm)$/i.test(file.name) || file.size === 0 || file.size > 250_000_000) {
                setFileError("Selecciona un video MP4, MOV o WebM de hasta 250 MB.");
                return;
              }
              setFileError("");
              upload(file);
            }}
          />
          <small>MP4, MOV o WebM. Hasta 2 minutos y 250 MB.</small>
        </label>
      )}
      {fileError && <p role="alert">{fileError}</p>}
    </section>
  );
}
