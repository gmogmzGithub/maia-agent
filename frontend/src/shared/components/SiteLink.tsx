"use client";

import Link from "next/link";
import { createContext, useContext, type ComponentProps } from "react";

export const SitePrefix = createContext("");

export function useSiteHref() {
  const prefix = useContext(SitePrefix);
  return (href: string) => {
    if (!prefix || !/^\/(?:[?#]|$|(?:crm|propiedades|propietarios|equipo\/invitacion)(?:[/?#]|$))/.test(href)) {
      return href;
    }
    return prefix + href.replace(/^\/(?=[?#]|$)/, "");
  };
}

export default function SiteLink({ href, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { href: string }) {
  const siteHref = useSiteHref();
  return <Link {...props} href={siteHref(href)} />;
}

export function SiteAnchor({ href, ...props }: ComponentProps<"a">) {
  const siteHref = useSiteHref();
  return <a {...props} href={href ? siteHref(href) : href} />;
}
