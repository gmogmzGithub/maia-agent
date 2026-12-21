"use client";

import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import Header from "@/shared/components/Header";
import Chat from "@/main-website/components/Chat";
import Inventory from "@/main-website/components/Inventory";
import useConversation from "@/main-website/conversation/useConversation";
import useConversationLayout from "@/main-website/conversation/useConversationLayout";
import { isPlainWebsiteClick, websiteView, type WebsiteView } from "@/shared/lib/website-navigation";
import { regionForLocation, type InventoryRegion } from "@/main-website/lib/inventory-regions";
import "@/main-website/styles/landing.css";
import "@/main-website/styles/chat-properties.css";
import "@/main-website/styles/conversation-view.css";

export default function Home() {
  const [viewHash, setViewHash] = useState("");
  const [priorityRegion, setPriorityRegion] = useState<InventoryRegion | null>(null);
  const [locationNotice, setLocationNotice] = useState("");
  const locationRequest = useRef<Promise<InventoryRegion | null> | null>(null);
  const getLocationRegion = useCallback(async () => {
    const request = locationRequest.current;
    if (!request) return null;
    let timeout: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([
        request,
        new Promise<null>((resolve) => { timeout = setTimeout(() => resolve(null), 750); }),
      ]);
    } catch {
      return null;
    } finally {
      clearTimeout(timeout);
    }
  }, []);
  const root = useRef<HTMLDivElement>(null);
  const messages = useRef<HTMLDivElement>(null);
  const chat = useConversation(getLocationRegion);
  const { conversation, sending, canRetry } = chat;
  const hasMessages = !!conversation && (!!conversation.messages.length || conversation.processing || conversation.has_interest);
  const active = hasMessages || sending || canRetry;
  const inventoryView = viewHash === websiteView.inventory;
  const homeView = viewHash === websiteView.home;
  const expanded = active && !inventoryView && !homeView;

  useEffect(() => {
    if (!navigator.geolocation) return;
    let active = true;
    locationRequest.current ??= new Promise<GeolocationPosition>((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(resolve, reject, { timeout: 7000 });
    }).then(({ coords }) => regionForLocation(coords));
    void locationRequest.current.then((region) => {
      if (!active) return;
      setPriorityRegion(region);
      if (!region) setLocationNotice("Tu ciudad aún no tiene una zona prioritaria. Mostramos el inventario general.");
    }).catch(() => {
      // The general inventory is available while permission is pending or unavailable.
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const readView = () => setViewHash(window.location.hash);
    readView();
    window.addEventListener("hashchange", readView);
    window.addEventListener("popstate", readView);
    return () => {
      window.removeEventListener("hashchange", readView);
      window.removeEventListener("popstate", readView);
    };
  }, []);

  useConversationLayout(root, messages, expanded, conversation?.messages.length, !expanded && !inventoryView);

  useEffect(() => {
    if (inventoryView) document.getElementById("inventario")?.scrollIntoView();
    if (homeView) window.scrollTo({ top: 0, behavior: "instant" });
  }, [inventoryView, homeView]);

  function navigateTo(hash: WebsiteView) {
    if (window.location.hash !== hash) window.history.pushState(null, "", hash);
    setViewHash(hash);
  }

  function navigateLink(event: MouseEvent<HTMLAnchorElement>, hash: WebsiteView) {
    if (!isPlainWebsiteClick(event)) return;
    event.preventDefault();
    navigateTo(hash);
    if (hash === viewHash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }

  function openInventory(event: MouseEvent<HTMLAnchorElement>) {
    navigateLink(event, websiteView.inventory);
  }

  function openPropertyInterest(event: MouseEvent<HTMLAnchorElement>, propertyId: number) {
    if (!isPlainWebsiteClick(event) || chat.available !== true || sending) return;
    event.preventDefault();
    navigateTo(websiteView.conversation);
    void chat.expressInterest(propertyId);
  }

  return (
    <div id="conversacion" ref={root} className={`home-page${expanded ? " conversation-active" : ""}`}>
      <Header onHomeClick={(event) => navigateLink(event, websiteView.home)} onPropertiesClick={openInventory} />
      <main>
        <section hidden={active && inventoryView} className="conversation-landing" aria-label="Busca conversando con Maia">
          <Chat
            chat={chat}
            messages={messages}
            hasMessages={hasMessages}
            active={active}
            homeView={homeView}
            onPropertiesClick={openInventory}
            onOpenConversation={() => {
              if (!expanded) navigateTo(websiteView.conversation);
            }}
          />
          {!expanded && (
            <a href={websiteView.inventory} onClick={openInventory} className="explore-inventory">
              <span className="explore-label">
                Explora todas las propiedades
                <small>Desliza hacia abajo</small>
              </span>
              <span className="explore-arrow" aria-hidden="true"><span>↓</span></span>
            </a>
          )}
        </section>
        <div hidden={expanded}>
          {active && inventoryView && <div className="inventory-return">
            <button className="button secondary" onClick={() => navigateTo(websiteView.conversation)}>
              ← Volver a la conversación
            </button>
          </div>}
          <Inventory priorityRegion={priorityRegion} locationNotice={locationNotice} onInterestLink={openPropertyInterest} />
        </div>
      </main>
      <footer hidden={expanded}>
        <span className="footer-brand">maia.</span>
        <p>Un lugar para tu siguiente etapa.</p>
        <span>Guadalajara · Zapopan · Tlaquepaque · Tonalá</span>
      </footer>
    </div>
  );
}
