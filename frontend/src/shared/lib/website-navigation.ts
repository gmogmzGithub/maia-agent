import type { MouseEvent } from "react";
import { sitePath } from "./site-routes";

export const websiteView = {
  home: "#inicio",
  inventory: "#inventario",
  conversation: "#conversacion",
} as const;

export type WebsiteView = (typeof websiteView)[keyof typeof websiteView];

export function isPlainWebsiteClick(event: MouseEvent<HTMLAnchorElement>): boolean {
  return !event.defaultPrevented && event.button === 0 &&
    !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

const interestParameter = "propiedad";

export function propertyInterestHref(propertyId: number): string {
  const search = new URLSearchParams({ [interestParameter]: String(propertyId) });
  return `${sitePath.home}?${search}${websiteView.conversation}`;
}

export function propertyInterest(location: URL): string | null {
  return location.searchParams.get(interestParameter);
}

export function consumePropertyInterest(propertyId: string | null) {
  const location = new URL(window.location.href);
  if (propertyInterest(location) !== propertyId || propertyId === null) return;
  location.searchParams.delete(interestParameter);
  window.history.replaceState(window.history.state, "", location);
}
