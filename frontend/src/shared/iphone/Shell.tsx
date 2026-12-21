"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { SitePrefix } from "@/shared/components/SiteLink";
import "./shell.css";

type Insets = { top: number; bottom: number; left: number; right: number; controls: number };

declare global {
  interface Window {
    maiaIPhoneInsets?: Insets;
  }
}

export default function IPhoneShell({ children }: { children: ReactNode }) {
  const shell = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const applyInsets = () => {
      const insets = window.maiaIPhoneInsets;
      if (!insets) return;
      for (const side of ["top", "bottom", "left", "right", "controls"] as const) {
        if (Number.isFinite(insets[side]) && insets[side] >= 0) {
          shell.current?.style.setProperty(`--iphone-${side}`, `${insets[side]}px`);
        }
      }
    };
    applyInsets();
    window.addEventListener("maia:iphone-insets", applyInsets);
    return () => window.removeEventListener("maia:iphone-insets", applyInsets);
  }, []);

  return (
    <SitePrefix.Provider value="/iphone">
      <div className="iphone-shell" ref={shell}>{children}</div>
    </SitePrefix.Provider>
  );
}
