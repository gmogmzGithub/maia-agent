"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import Header from "@/shared/components/Header";
import Chat from "@/main-website/components/Chat";
import Inventory from "@/main-website/components/Inventory";
import { regionForLocation, type InventoryRegion } from "@/main-website/lib/inventory-regions";
import "@/main-website/styles/landing.css";
import "@/main-website/styles/chat-properties.css";
import "@/main-website/styles/conversation-view.css";

type ViewHash = "#inicio" | "#inventario" | "#conversacion";

export default function Home() {
  const [hasConversation, setHasConversation] = useState(false);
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
  const inventoryView = viewHash === "#inventario";
  const homeView = viewHash === "#inicio";
  const expanded = hasConversation && !inventoryView && !homeView;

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

  useLayoutEffect(() => {
    const page = root.current;
    if (!expanded || !page) return;
    window.scrollTo({ top: 0, behavior: "instant" });
    const viewport = window.visualViewport;
    const keepFieldVisible = () => {
      if (!page.hasAttribute("data-keyboard-open")) return;
      const field = document.activeElement;
      if (!(field instanceof HTMLElement)) return;
      const pane = field.closest<HTMLElement>(".chat-messages");
      if (!pane || !page.contains(pane) || field === pane) return;
      const bounds = pane.getBoundingClientRect();
      const input = field.getBoundingClientRect();
      if (input.bottom > bounds.bottom - 12) {
        pane.scrollTop += input.bottom - bounds.bottom + 12;
      } else if (input.top < bounds.top + 12) {
        pane.scrollTop += input.top - bounds.top - 12;
      }
    };
    const update = () => {
      const height = viewport?.height ?? window.innerHeight;
      page.style.setProperty("--conversation-height", `${height}px`);
      page.style.setProperty("--conversation-top", `${viewport?.offsetTop ?? 0}px`);
      const unscaledHeight = height * (viewport?.scale ?? 1);
      page.toggleAttribute("data-keyboard-open", unscaledHeight < document.documentElement.clientHeight - 100);
      keepFieldVisible();
    };
    update();
    page.addEventListener("focusin", keepFieldVisible);
    viewport?.addEventListener("resize", update);
    viewport?.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      viewport?.removeEventListener("resize", update);
      viewport?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
      page.removeEventListener("focusin", keepFieldVisible);
      page.style.removeProperty("--conversation-height");
      page.style.removeProperty("--conversation-top");
      page.removeAttribute("data-keyboard-open");
    };
  }, [expanded]);

  useEffect(() => {
    if (inventoryView) document.getElementById("inventario")?.scrollIntoView();
    if (homeView) window.scrollTo({ top: 0, behavior: "instant" });
  }, [inventoryView, homeView]);

  function navigateTo(hash: ViewHash) {
    if (window.location.hash !== hash) window.history.pushState(null, "", hash);
    setViewHash(hash);
  }

  function navigateLink(event: MouseEvent<HTMLAnchorElement>, hash: ViewHash) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigateTo(hash);
    if (hash === viewHash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }

  function openInventory(event: MouseEvent<HTMLAnchorElement>) {
    navigateLink(event, "#inventario");
  }

  return (
    <div id="conversacion" ref={root} className={`home-page${expanded ? " conversation-active" : ""}`}>
      <Header onHomeClick={(event) => navigateLink(event, "#inicio")} onPropertiesClick={openInventory} />
      <main>
        <section hidden={hasConversation && inventoryView} className="conversation-landing" aria-label="Busca conversando con Maia">
          <Chat
            getLocationRegion={getLocationRegion}
            homeView={homeView}
            onActivityChange={setHasConversation}
            onPropertiesClick={openInventory}
            onOpenConversation={() => {
              if (!expanded) navigateTo("#conversacion");
            }}
          />
          {!expanded && (
            <a href="#inventario" onClick={openInventory} className="explore-inventory">
              <span className="explore-label">
                Explora todas las propiedades
                <small>Desliza hacia abajo</small>
              </span>
              <span className="explore-arrow" aria-hidden="true"><span>↓</span></span>
            </a>
          )}
        </section>
        <div hidden={expanded}>
          {hasConversation && inventoryView && <div className="inventory-return">
            <button className="button secondary" onClick={() => navigateTo("#conversacion")}>
              ← Volver a la conversación
            </button>
          </div>}
          <Inventory priorityRegion={priorityRegion} locationNotice={locationNotice} />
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
