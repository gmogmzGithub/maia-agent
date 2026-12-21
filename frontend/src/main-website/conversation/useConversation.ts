"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { api, session } from "@/shared/lib/api";
import { consumePropertyInterest, propertyInterest } from "@/shared/lib/website-navigation";
import { useLiveRefresh } from "@/shared/hooks/useLiveRefresh";
import type { InventoryRegion } from "@/main-website/lib/inventory-regions";
import { ConversationSession } from "./session";

import { conversationStorageKey as storageKey } from "./storage";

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
    const propertyId = propertyInterest(new URL(window.location.href));
    void controller.start(propertyId, () => consumePropertyInterest(propertyId));
    return () => controller.stop();
  }, [controller]);
  return { ...state, sendMessage: controller.send, expressInterest: controller.expressInterest, setText: controller.setText,
    updateConversation: controller.update, newSearch: controller.newSearch,
    retry: controller.retry, refresh: controller.refreshAfterError };
}
