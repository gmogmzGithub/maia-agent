"use client";
import { useEffect, useRef, useState } from "react";
export type LiveState = "connecting" | "live" | "paused" | "retrying";

/** Visible reads only: single flight, immediate wake-up, bounded reconnect backoff. */
export function useLiveRefresh(refresh: () => Promise<unknown>, enabled = true) {
  const latest = useRef(refresh);
  latest.current = refresh;
  const [state, setState] = useState<LiveState>("connecting");
  useEffect(() => {
    if (!enabled) { setState("paused"); return; }
    let disposed = false, running = false, wakePending = false, failures = 0;
    let timer: number | undefined;
    const run = async () => {
      if (disposed) return;
      if (document.hidden) { setState("paused"); return; }
      if (running) { wakePending = true; return; }
      running = true;
      try {
        await latest.current();
        failures = 0;
        if (!disposed) setState("live");
      } catch {
        failures = Math.min(failures + 1, 4);
        if (!disposed) setState("retrying");
      } finally {
        running = false;
        if (!disposed) {
          timer = window.setTimeout(() => void run(), wakePending ? 0 : Math.min(30000, 2000 * 2 ** failures));
          wakePending = false;
        }
      }
    };
    const wake = () => { window.clearTimeout(timer); void run(); };
    window.addEventListener("focus", wake);
    window.addEventListener("online", wake);
    window.addEventListener("maia:crm-updated", wake);
    document.addEventListener("visibilitychange", wake);
    void run();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      window.removeEventListener("focus", wake);
      window.removeEventListener("online", wake);
      window.removeEventListener("maia:crm-updated", wake);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [enabled]);
  return state;
}
