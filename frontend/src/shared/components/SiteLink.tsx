"use client";

import Link from "next/link";
import { siteHref } from "@/shared/lib/site-routes";
import { createContext, useContext, type ComponentProps } from "react";

export const SiteSurface = createContext<"browser" | "iphone">("browser");

export function useSiteHref() {
  const surface = useContext(SiteSurface);
  return (href: string) => siteHref(href, surface);
}

export default function SiteLink({ href, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { href: string }) {
  const siteHref = useSiteHref();
  return <Link {...props} href={siteHref(href)} />;
}

export function SiteAnchor({ href, ...props }: ComponentProps<"a">) {
  const siteHref = useSiteHref();
  return <a {...props} href={href ? siteHref(href) : href} />;
}
