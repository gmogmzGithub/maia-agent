"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import PublicPhoto, { usePublicPhoto } from "@/shared/components/PublicPhoto";
import { PropertyPhoto } from "@/shared/components/PropertyCard";
import { type Property } from "@/shared/lib/api";
import "@/main-website/styles/property-gallery.css";

type Point = { x: number; y: number };
const MAX_ZOOM = 3;

export default function PropertyGallery({ property }: { property: Property }) {
  const photos = property.photos;
  const [index, setIndex] = useState<number | null>(null);
  const [zoom, setZoom] = useState(1);
  const dialog = useRef<HTMLDialogElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const thumbnail = useRef<HTMLButtonElement>(null);
  const zoomLevel = useRef(1);
  const scrollTarget = useRef<Point | null>(null);
  const pointers = useRef(new Map<number, Point>());
  const swipeStart = useRef<Point | null>(null);
  const moved = useRef(false);
  const titleId = useId();
  const source = index === null ? undefined : photos[index];
  const isOpen = source !== undefined;
  const viewerPhoto = usePublicPhoto(source);

  useEffect(() => {
    const element = dialog.current;
    if (isOpen && element && !element.open) {
      element.showModal();
      closeButton.current?.focus({ preventScroll: true });
    }
    if (!isOpen && element?.open) element.close();
  }, [isOpen]);

  useLayoutEffect(() => {
    if (!scrollTarget.current || !stage.current) return;
    stage.current.scrollTo(scrollTarget.current.x, scrollTarget.current.y);
    scrollTarget.current = null;
  }, [zoom, index]);

  useEffect(() => {
    if (isOpen) thumbnail.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [index, isOpen]);

  function showPhoto(position: number) {
    if (position < 0 || position >= photos.length || position === index) return;
    zoomLevel.current = 1;
    scrollTarget.current = { x: 0, y: 0 };
    setZoom(1);
    viewerPhoto.retry();
    setIndex(position);
  }

  const changeZoom = useCallback((value: number, point?: Point) => {
    const element = stage.current;
    if (!element) return;
    const previous = zoomLevel.current;
    const next = Math.min(MAX_ZOOM, Math.max(1, value));
    if (next === previous) return;
    const bounds = element.getBoundingClientRect();
    const x = point ? point.x - bounds.left : bounds.width / 2;
    const y = point ? point.y - bounds.top : bounds.height / 2;
    const current = scrollTarget.current ?? { x: element.scrollLeft, y: element.scrollTop };
    scrollTarget.current = {
      x: (current.x + x) * next / previous - x,
      y: (current.y + y) * next / previous - y,
    };
    zoomLevel.current = next;
    setZoom(next);
  }, []);

  useEffect(() => {
    const element = stage.current;
    if (!isOpen || !element) return;
    function pinch(event: WheelEvent) {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      changeZoom(zoomLevel.current * Math.exp(-event.deltaY / 180),
        { x: event.clientX, y: event.clientY });
    }
    element.addEventListener("wheel", pinch, { passive: false });
    return () => element.removeEventListener("wheel", pinch);
  }, [isOpen, changeZoom]);

  if (!photos.length) return <PropertyPhoto property={property} />;

  return (
    <section className="detail-gallery" aria-label="Fotografías del inmueble">
      <button
        type="button"
        className="detail-gallery-cover"
        aria-label={photos.length === 1 ? "Ampliar foto" : `Ver las ${photos.length} fotos`}
        onClick={(event) => { opener.current = event.currentTarget; showPhoto(0); }}
      >
        <PublicPhoto
          src={photos[0]}
          alt={`Foto principal de ${property.title}`}
          fallback={<span className="detail-gallery-unavailable">La foto principal no se pudo cargar.</span>}
        />
        <span>{photos.length === 1 ? "Ampliar foto" : `Ver las ${photos.length} fotos`} <span aria-hidden>↗</span></span>
      </button>
      {photos.length > 1 && (
        <div className="detail-gallery-preview" aria-label="Vistas previas">
          {photos.slice(1, 5).map((photo, position) => (
            <button
              type="button"
              key={position}
              aria-label={`Ampliar foto ${position + 2}`}
              onClick={(event) => { opener.current = event.currentTarget; showPhoto(position + 1); }}
            >
              <PublicPhoto src={photo} alt="" loading="lazy" fallback={<span aria-hidden="true">Sin foto</span>} />
            </button>
          ))}
        </div>
      )}

      <dialog
        ref={dialog}
        className="property-viewer"
        aria-labelledby={titleId}
        onClose={() => {
          setIndex(null);
          pointers.current.clear();
          opener.current?.focus({ preventScroll: true });
        }}
        onKeyDown={(event) => {
          if (index === null) return;
          if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault();
            showPhoto(index + (event.key === "ArrowRight" ? 1 : -1));
          } else if (event.key === "+" || event.key === "-" || event.key === "0") {
            event.preventDefault();
            changeZoom(event.key === "0" ? 1 : zoomLevel.current + (event.key === "+" ? 0.5 : -0.5));
          }
        }}
      >
        {source && index !== null && (
          <>
            <header className="property-viewer-header">
              <div>
                <h2 id={titleId}>{property.title}</h2>
                <p aria-live="polite">Foto {index + 1} de {photos.length}</p>
              </div>
              <div className="property-viewer-controls" aria-label="Controles de la imagen">
                <button type="button" aria-label="Reducir foto" disabled={zoom === 1}
                  onClick={() => changeZoom(zoomLevel.current - 0.5)}>−</button>
                <button type="button" aria-label="Restablecer tamaño" title="Restablecer tamaño"
                  onClick={() => changeZoom(1)}>{Math.round(zoom * 100)}%</button>
                <button type="button" aria-label="Ampliar foto" disabled={zoom === MAX_ZOOM}
                  onClick={() => changeZoom(zoomLevel.current + 0.5)}>+</button>
                <button ref={closeButton} type="button" aria-label="Cerrar galería"
                  onClick={() => dialog.current?.close()}>×</button>
              </div>
            </header>

            <div className="property-viewer-body">
              <div
                ref={stage}
                className="property-viewer-stage"
                data-zoomed={zoom > 1}
                onPointerDown={(event) => {
                  if (event.button !== 0 || viewerPhoto.unavailable) return;
                  const point = { x: event.clientX, y: event.clientY };
                  if (!pointers.current.size) {
                    swipeStart.current = point;
                    moved.current = false;
                  } else {
                    swipeStart.current = null;
                    moved.current = true;
                  }
                  pointers.current.set(event.pointerId, point);
                  event.currentTarget.setPointerCapture(event.pointerId);
                }}
                onPointerMove={(event) => {
                  const before = pointers.current.get(event.pointerId);
                  if (!before) return;
                  const after = { x: event.clientX, y: event.clientY };
                  pointers.current.set(event.pointerId, after);
                  const other = [...pointers.current.entries()].find(([id]) => id !== event.pointerId)?.[1];
                  if (other) {
                    const distance = Math.hypot(before.x - other.x, before.y - other.y);
                    if (distance > 0) changeZoom(
                      zoomLevel.current * Math.hypot(after.x - other.x, after.y - other.y) / distance,
                      { x: (after.x + other.x) / 2, y: (after.y + other.y) / 2 },
                    );
                  } else {
                    const start = swipeStart.current;
                    if (start && Math.hypot(after.x - start.x, after.y - start.y) > 8) moved.current = true;
                    if (zoomLevel.current > 1) {
                      event.currentTarget.scrollBy(before.x - after.x, before.y - after.y);
                    }
                  }
                }}
                onPointerUp={(event) => {
                  pointers.current.delete(event.pointerId);
                  const start = swipeStart.current;
                  swipeStart.current = null;
                  if (!start || zoomLevel.current > 1) return;
                  const x = event.clientX - start.x;
                  const y = event.clientY - start.y;
                  if (Math.abs(x) >= 45 && Math.abs(x) > Math.abs(y)) {
                    moved.current = true;
                    showPhoto(index + (x < 0 ? 1 : -1));
                  }
                }}
                onPointerCancel={(event) => {
                  pointers.current.delete(event.pointerId);
                  swipeStart.current = null;
                  moved.current = true;
                }}
                onClick={(event) => {
                  if (!moved.current && !viewerPhoto.unavailable) changeZoom(
                    zoomLevel.current === 1 ? 2 : 1, { x: event.clientX, y: event.clientY },
                  );
                }}
              >
                {viewerPhoto.unavailable ? (
                  <p className="property-viewer-error" role="status">Esta foto no se pudo cargar.</p>
                ) : (
                  <img
                    key={source}
                    src={source}
                    alt={`${property.title}, foto ${index + 1}`}
                    draggable={false}
                    style={{ width: `${zoom * 100}%`, height: `${zoom * 100}%` }}
                    onError={viewerPhoto.markFailed}
                  />
                )}
              </div>
              {photos.length > 1 && <>
                <button type="button" className="property-viewer-previous" aria-label="Foto anterior"
                  disabled={index === 0} onClick={() => showPhoto(index - 1)}>‹</button>
                <button type="button" className="property-viewer-next" aria-label="Foto siguiente"
                  disabled={index === photos.length - 1} onClick={() => showPhoto(index + 1)}>›</button>
              </>}
            </div>

            {photos.length > 1 && (
              <nav className="property-viewer-thumbnails" aria-label="Miniaturas">
                {photos.map((photo, position) => (
                  <button
                    type="button"
                    key={position}
                    ref={position === index ? thumbnail : undefined}
                    aria-label={`Ir a la foto ${position + 1}`}
                    aria-current={position === index ? "true" : undefined}
                    onClick={() => showPhoto(position)}
                  >
                    <PublicPhoto src={photo} alt="" loading="lazy" fallback={<span aria-hidden="true">Sin foto</span>} />
                  </button>
                ))}
              </nav>
            )}
          </>
        )}
      </dialog>
    </section>
  );
}
