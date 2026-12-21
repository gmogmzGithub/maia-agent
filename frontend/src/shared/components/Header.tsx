"use client";

import { sitePath } from "@/shared/lib/site-routes";
import { websiteView } from "@/shared/lib/website-navigation";
import Link, { SiteAnchor } from "@/shared/components/SiteLink";
import { useId, useRef, useState, type MouseEventHandler } from "react";

export default function Header({
  crm = false,
  onHomeClick,
  onPropertiesClick,
  className = "",
}: {
  crm?: boolean;
  onHomeClick?: MouseEventHandler<HTMLAnchorElement>;
  onPropertiesClick?: MouseEventHandler<HTMLAnchorElement>;
  className?: string;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuId = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  return (
    <header
      id="inicio"
      className={`site-header ${crm ? "" : "site-header-public"} ${className}`.trim()}
      onKeyDown={(event) => {
        if (event.key === "Escape" && menuOpen) {
          setMenuOpen(false);
          toggle.current?.focus();
        }
      }}
    >
      <Link href={`${sitePath.home}${websiteView.home}`} onClick={onHomeClick} className="brand" aria-label="Maia, inicio">
        <svg
          width="28"
          height="30"
          viewBox="0 0 28 30"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M3 26V12L14 3l11 9v14M10 26V16h8v10"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinejoin="round"
          />
          <path d="M10 16l4.5 2v10L10 26z" fill="currentColor" />
        </svg>
        <span>
          maia<span className="brand-dot">.</span>
        </span>
      </Link>
      {!crm && (
        <button
          ref={toggle}
          type="button"
          className="site-menu-toggle"
          aria-expanded={menuOpen}
          aria-controls={menuId}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          Menú
        </button>
      )}
      <nav
        id={menuId}
        aria-label="Navegación principal"
        data-open={menuOpen || undefined}
        onClick={(event) => {
          if ((event.target as HTMLElement).closest("a")) setMenuOpen(false);
        }}
      >
        {crm && (
          <Link className="crm-mobile-site" href={sitePath.home}>
            Ver sitio <span aria-hidden="true">↗</span>
          </Link>
        )}
        <Link href={sitePath.owners}>Vende o renta tu propiedad</Link>
        <Link href={`${sitePath.home}${websiteView.inventory}`} onClick={onPropertiesClick}>
          Propiedades
        </Link>
        {!crm && (
          <>
            <SiteAnchor href={`${sitePath.owners}?account=register`}>Crear cuenta</SiteAnchor>
            <SiteAnchor href={`${sitePath.owners}?account=login`}>Iniciar sesión</SiteAnchor>
          </>
        )}
        <Link className={crm ? "nav-active" : ""} href={sitePath.crm}>
          Acceso al equipo <span aria-hidden="true">↗</span>
        </Link>
      </nav>
    </header>
  );
}
