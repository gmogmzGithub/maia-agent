"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { api, session } from "@/shared/lib/api";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import type { InventoryRegion } from "@/main-website/lib/inventory-regions";
import { ConversationSession } from "./session";

const storageKey = "maia-conversation";

/** Browser adapter. Session policy is independent of React, storage and real timers. */
export default function useConversation(getLocationRegion: () => Promise<InventoryRegion | null>) {
  const [controller] = useState(() => new ConversationSession({
    request: api, session,
    getLocationRegion,
    saved: {
      get: () => localStorage.getItem(storageKey),
      set: (id) => localStorage.setItem(storageKey, id),
      clear: () => localStorage.removeItem(storageKey),
    },
    id: () => crypto.randomUUID(),
    schedule: (callback, delay) => globalThis.setTimeout(callback, delay),
    cancel: (timer) => globalThis.clearTimeout(timer),
  }));
  const state = useSyncExternalStore(controller.subscribe, controller.snapshot, controller.snapshot);
  const conversation = state.conversation;
  useLiveRefresh(controller.refreshIdle, !!conversation && !conversation.processing &&
    !conversation.visits_processing && !state.sending);
  useEffect(() => {
    const propertyId = new URLSearchParams(window.location.search).get("propiedad");
    void controller.start(propertyId, () => {
      const url = new URL(window.location.href);
      url.searchParams.delete("propiedad");
      window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
    });
    return () => controller.stop();
  }, [controller]);
  return { ...state, sendMessage: controller.send, setText: controller.setText,
    updateConversation: controller.update, newSearch: controller.newSearch,
    retry: controller.retry, refresh: controller.refreshAfterError };
}
