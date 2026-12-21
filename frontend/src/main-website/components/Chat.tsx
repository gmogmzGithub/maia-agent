"use client";
import ErrorNotice from "@/shared/components/ErrorFeedback";

import { useEffect, useRef, type MouseEventHandler } from "react";
import ContactCard from "@/main-website/components/ContactCard";
import VisitCard from "@/main-website/components/VisitCard";
import Replies from "@/main-website/conversation/Replies";
import useConversation from "@/main-website/conversation/useConversation";
import useSearchSuggestion from "@/main-website/components/useSearchSuggestion";
import type { InventoryRegion } from "@/main-website/lib/inventory-regions";

export default function Chat({ homeView, onActivityChange, onPropertiesClick, onOpenConversation, getLocationRegion }: {
  homeView: boolean;
  getLocationRegion: () => Promise<InventoryRegion | null>;
  onActivityChange: (active: boolean) => void;
  onPropertiesClick: MouseEventHandler<HTMLAnchorElement>;
  onOpenConversation: () => void;
}) {
  const { conversation, text, setText, error, sending, waitingLong, available,
    canRetry, canRefresh, sendMessage, updateConversation, newSearch, retry, refresh } = useConversation(getLocationRegion);
  const messages = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const pane = messages.current;
    if (!pane) return;
    const history = pane.querySelectorAll(".chat-message");
    const cards = history[history.length - 1]?.querySelector(".chat-properties");
    const bottom = pane.scrollHeight - pane.clientHeight;
    // In a short viewport, start at the photos instead of the foot of the cards.
    const top = cards
      ? pane.scrollTop + cards.getBoundingClientRect().top - pane.getBoundingClientRect().top
      : bottom;
    pane.scrollTo({
      top: Math.min(bottom, top),
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  }, [conversation?.messages.length]);
  function send(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim() || sending || available !== true) return;
    onOpenConversation();
    void sendMessage(text);
  }

  const hasMessages = !!conversation && (!!conversation.messages.length || conversation.processing || conversation.has_interest);
  const active = hasMessages || sending || canRetry;
  const showHomeActions = homeView && hasMessages;
  useEffect(() => onActivityChange(active), [active, onActivityChange]);
  const searchSuggestion = useSearchSuggestion(!hasMessages && text.length === 0);
  return (
    <div
      className={`chat-shell landing-chat ${hasMessages && !showHomeActions ? "has-messages" : "is-empty"}`}
      data-show-home-actions={showHomeActions || undefined}
    >
      <div className="landing-intro">
        <h1>¿Dónde te gustaría vivir?</h1>
        {!showHomeActions && <p>Escribe lo que buscas. Maia te ayuda a encontrarlo.</p>}
      </div>
      {showHomeActions && (
        <div className="chat-home-actions">
          <button type="button" className="button primary" onClick={onOpenConversation}>
            Continuar conversación
          </button>
          <button type="button" className="button secondary" disabled={sending} onClick={() => {
            newSearch();
            requestAnimationFrame(() => input.current?.focus());
          }}>
            Nueva búsqueda
          </button>
        </div>
      )}
      {hasMessages && (
        <div className="chat-heading">
          <span className="conversation-label">Tu búsqueda con Maia</span>
          <div className="chat-heading-actions">
            <a href="#inventario" onClick={onPropertiesClick} className="link-button">Ver propiedades</a>
            <button
              className="link-button"
              disabled={sending}
              onClick={() => {
                newSearch();
                input.current?.focus();
              }}
            >
              Nueva búsqueda
            </button>
          </div>
        </div>
      )}
        <div
          className={hasMessages ? "chat-messages" : "chat-feedback"}
          ref={messages}
          tabIndex={hasMessages ? 0 : undefined}
          role={hasMessages ? "region" : undefined}
          aria-label={hasMessages ? "Historial y gestiones de la conversación" : undefined}
          aria-live="polite"
          aria-busy={conversation?.processing ?? false}
        >
          {conversation && <Replies conversation={conversation} sending={sending} available={available}
            updateConversation={updateConversation}
            onInterest={(property) => void sendMessage(`Me interesa ${property.title}. ¿Me puedes dar más información?`, false, property.id)} />}
          {conversation?.processing && (
            <div className="typing" role="status">
              <span>● ● ●</span>
              {waitingLong
                ? "Estoy revisando la información para responderte."
                : "Maia está revisando tu búsqueda…"}
            </div>
          )}
      {available === false && (
        <div className="notice">
          El asistente todavía no está disponible. Puedes explorar el inventario
          con los filtros.
        </div>
      )}
      {conversation?.automation_paused && (
        <div className="notice">
          La atención automática está pausada por el equipo. Tus mensajes siguen
          guardándose para el asesor.
        </div>
      )}
      {conversation && (
        <VisitCard
          conversation={conversation}
          showProposal={!conversation.structured_reply}
          onChange={updateConversation}
        />
      )}
      {conversation && !conversation.structured_reply && (
        <ContactCard
          key={conversation.id}
          conversation={conversation}
          onChange={updateConversation}
        />
      )}
      {conversation?.structured_reply && conversation.contact_registered && (
        <details className="contact-preferences">
          <summary>Mi contacto y preferencias de WhatsApp</summary>
          <ContactCard conversation={conversation} onChange={updateConversation} />
        </details>
      )}
      {error && (
        <ErrorNotice retry={canRetry ? retry : canRefresh ? refresh : undefined}>
          {error}{" "}
          {canRetry && <button type="button" className="link-button" disabled={sending}
            onClick={retry}>Reintentar envío</button>}{" "}
          {canRefresh && <button type="button" className="link-button" onClick={refresh}>Actualizar</button>}
        </ErrorNotice>
      )}
        </div>
      <form className="chat-form" onSubmit={send}>
        <span className="composer-home" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 32 32" fill="none">
            <path
              d="M3 15.5 14.5 6l4 3.3M6 13v14h17V17M12 27v-8h5v8"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path d="M25 2.5Q26 7 30.5 8Q26 9 25 13.5Q24 9 19.5 8Q24 7 25 2.5Z" fill="currentColor" />
          </svg>
        </span>
        <label className="sr-only" htmlFor="chat-input">
          Describe la propiedad que buscas
        </label>
        <textarea
          ref={input}
          id="chat-input"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={hasMessages ? "Continuemos la conversación…" : searchSuggestion}
          rows={1}
          maxLength={10000}
          disabled={available === false}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <button
          type="submit"
          className="send-button"
          disabled={!text.trim() || sending || available !== true}
          aria-label="Enviar mensaje"
        >
          ↑
        </button>
      </form>
      {!active && (
        <div className="suggestions landing-suggestions">
          {[
            ["⌂", "Una casa en renta en Zapopan"],
            ["↗", "Un departamento hasta $25,000 al mes"],
            ["✧", "Todavía no sé, ayúdame a buscar"],
          ].map(([icon, label]) => (
            <button
              key={label}
              onClick={() => {
                setText(label);
                input.current?.focus();
              }}
            >
              <span className="suggestion-icon" aria-hidden="true">
                {icon}
              </span>
              {label}
              <span className="suggestion-arrow" aria-hidden="true">
                ↗
              </span>
            </button>
          ))}
        </div>
      )}
      {hasMessages && (
        <p className="chat-footnote">
          Busca a tu ritmo. Puedes cambiar lo que necesitas en cualquier
          momento.
        </p>
      )}
    </div>
  );
}
