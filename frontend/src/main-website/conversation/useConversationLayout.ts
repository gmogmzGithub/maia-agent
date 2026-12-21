"use client";

import { useLayoutEffect, type RefObject } from "react";

const fieldSpacing = 12;
const keyboardThreshold = 100;

function keyboardIsOpen(viewport: VisualViewport) {
  return viewport.height * viewport.scale < document.documentElement.clientHeight - keyboardThreshold;
}

function keepFocusedFieldVisible(page: HTMLElement, pane: HTMLElement): boolean {
  if (!page.hasAttribute("data-keyboard-open")) return false;
  const field = document.activeElement;
  if (!(field instanceof HTMLElement) || field === pane || !pane.contains(field)) return false;
  const bounds = pane.getBoundingClientRect();
  const input = field.getBoundingClientRect();
  const topLimit = bounds.top + fieldSpacing;
  const bottomLimit = bounds.bottom - fieldSpacing;
  let top = pane.scrollTop;
  if (input.bottom > bottomLimit) {
    top += input.bottom - bottomLimit;
  } else if (input.top < topLimit) {
    top += input.top - topLimit;
  }
  // Cancel any history animation before it can push the focused field away.
  pane.scrollTo({ top, behavior: "instant" });
  return true;
}

export default function useConversationLayout(
  root: RefObject<HTMLDivElement | null>,
  messages: RefObject<HTMLDivElement | null>,
  expanded: boolean,
  messageCount: number | undefined,
  landing: boolean,
) {
  useLayoutEffect(() => {
    const page = root.current;
    const viewport = window.visualViewport;
    if (!landing || !viewport || !page?.closest(".iphone-shell")) return;

    const composer = page.querySelector(".chat-form textarea");
    if (!composer) return;
    let beganAtTop = false;
    let keyboardOpened = false;
    let frame: number | undefined;
    const remember = () => {
      if (!keyboardOpened) beganAtTop = window.scrollY <= 1;
    };
    const restore = () => {
      if (document.hidden || !beganAtTop) return;
      if (keyboardIsOpen(viewport)) {
        keyboardOpened = true;
      } else if (keyboardOpened) {
        keyboardOpened = false;
        if (frame !== undefined) cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: "instant" }));
      }
    };

    composer.addEventListener("pointerdown", remember);
    composer.addEventListener("focus", remember);
    viewport.addEventListener("resize", restore);
    document.addEventListener("visibilitychange", restore);
    return () => {
      if (frame !== undefined) cancelAnimationFrame(frame);
      composer.removeEventListener("pointerdown", remember);
      composer.removeEventListener("focus", remember);
      viewport.removeEventListener("resize", restore);
      document.removeEventListener("visibilitychange", restore);
    };
  }, [landing, root]);

  useLayoutEffect(() => {
    const page = root.current;
    const pane = messages.current;
    if (!expanded || !page || !pane) return;

    window.scrollTo({ top: 0, behavior: "instant" });
    const viewport = window.visualViewport;
    const revealField = () => keepFocusedFieldVisible(page, pane);
    const update = () => {
      const height = viewport?.height ?? window.innerHeight;
      page.style.setProperty("--conversation-height", `${height}px`);
      page.style.setProperty("--conversation-top", `${viewport?.offsetTop ?? 0}px`);
      page.toggleAttribute("data-keyboard-open", viewport ? keyboardIsOpen(viewport) : false);
      revealField();
    };

    update();
    pane.addEventListener("focusin", revealField);
    viewport?.addEventListener("resize", update);
    viewport?.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      pane.removeEventListener("focusin", revealField);
      viewport?.removeEventListener("resize", update);
      viewport?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
      page.style.removeProperty("--conversation-height");
      page.style.removeProperty("--conversation-top");
      page.removeAttribute("data-keyboard-open");
    };
  }, [expanded, messages, root]);

  useLayoutEffect(() => {
    const page = root.current;
    const pane = messages.current;
    if (!page || !pane || !pane.clientHeight || keepFocusedFieldVisible(page, pane)) return;

    const history = pane.querySelectorAll(".chat-message");
    const cards = history[history.length - 1]?.querySelector(".chat-properties");
    const bottom = pane.scrollHeight - pane.clientHeight;
    // Start at the photos when the latest reply contains cards.
    const top = cards ? pane.scrollTop + cards.getBoundingClientRect().top - pane.getBoundingClientRect().top : bottom;
    pane.scrollTo({
      top: Math.min(bottom, top),
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
    });
  }, [messageCount, messages, root]);
}
