"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { BrowserHandoff } from "@/shared/components/BrowserHandoff";
import { SiteSurface } from "@/shared/components/SiteLink";
import "./shell.css";

type Insets = { top: number; bottom: number; left: number; right: number; controls: number };

declare global {
  interface Window {
    maiaIPhoneInsets?: Insets;
    webkit?: { messageHandlers?: { maiaOpenInBrowser?: { postMessage: (path: string) => void } } };
  }
}

function openInBrowser(path: string): boolean {
  const bridge = window.webkit?.messageHandlers?.maiaOpenInBrowser;
  if (!bridge) return false;
  bridge.postMessage(path);
  return true;
}

const insetVariables: Record<keyof Insets, string> = {
  top: "--site-safe-top",
  bottom: "--site-safe-bottom",
  left: "--site-safe-left",
  right: "--site-safe-right",
  controls: "--site-controls-bottom",
};

export default function IPhoneShell({ children }: { children: ReactNode }) {
  const shell = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const applyInsets = () => {
      const insets = window.maiaIPhoneInsets;
      if (!insets) return;
      for (const side of ["top", "bottom", "left", "right", "controls"] as const) {
        if (Number.isFinite(insets[side]) && insets[side] >= 0) {
          shell.current?.style.setProperty(insetVariables[side], `${insets[side]}px`);
        }
      }
    };
    applyInsets();
    window.addEventListener("maia:iphone-insets", applyInsets);
    const resetDocumentScroll = () => {
      window.history.scrollRestoration = "manual";
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
    };
    window.addEventListener("maia:iphone-home-reload", resetDocumentScroll);
    return () => {
      window.removeEventListener("maia:iphone-insets", applyInsets);
      window.removeEventListener("maia:iphone-home-reload", resetDocumentScroll);
    };
  }, []);

  return (
    <SiteSurface.Provider value="iphone">
      <BrowserHandoff.Provider value={openInBrowser}>
        <div className="iphone-shell" ref={shell}>{children}</div>
      </BrowserHandoff.Provider>
    </SiteSurface.Provider>
  );
}
