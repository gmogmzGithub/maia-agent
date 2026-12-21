"use client";

import { useEffect, useId, useState, type KeyboardEvent } from "react";
import { locationSuggestions, type LocationOption } from "@/main-website/lib/inventory-locations";

export default function InventoryLocation({ options, text, selected, invalid, onChange, onSelect }: {
  options: LocationOption[];
  text: string;
  selected: string;
  invalid: boolean;
  onChange: (text: string) => void;
  onSelect: (option: LocationOption) => void;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const matches = locationSuggestions(options, selected ? "" : text).slice(0, 12);
  const active = open ? matches[highlight] : undefined;
  useEffect(() => {
    if (active) document.getElementById(`${id}-option-${highlight}`)?.scrollIntoView({ block: "nearest" });
  }, [active, highlight, id]);

  function choose(option: LocationOption) {
    onSelect(option);
    setOpen(false);
    setHighlight(-1);
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setHighlight((current) => {
        const next = !open && event.key === "ArrowDown" ? 0 : current + (event.key === "ArrowDown" ? 1 : -1);
        return Math.max(0, Math.min(matches.length - 1, next));
      });
    }
    if (event.key === "Enter" && active) {
      event.preventDefault();
      choose(active);
    }
  }

  return (
    <div className="inventory-location-field">
      <label htmlFor={id}>Ubicación</label>
      <div className="inventory-location-input">
        <input
          id={id}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={`${id}-options`}
          aria-activedescendant={active ? `${id}-option-${highlight}` : undefined}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-error` : undefined}
          autoComplete="off"
          placeholder="Ciudad o municipio"
          value={text}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
            setHighlight(-1);
          }}
          onFocus={() => { setOpen(true); setHighlight(-1); }}
          onBlur={() => setOpen(false)}
          onKeyDown={handleKey}
        />
        {text && (
          <button type="button" className="inventory-location-clear" aria-label="Quitar ubicación" onClick={() => {
            onChange("");
            setOpen(false);
            setHighlight(-1);
          }}>×</button>
        )}
      </div>
      {open && (
        <ul className="inventory-location-options" role="listbox" id={`${id}-options`} aria-label="Ubicaciones">
          {matches.map((option, index) => (
            <li
              key={option.key}
              id={`${id}-option-${index}`}
              role="option"
              aria-selected={index === highlight}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(option)}
            >
              <span>{option.label}</span>
              {option.detail !== option.label && <small>{option.detail}</small>}
            </li>
          ))}
          {!matches.length && <li role="presentation">Sin ubicaciones con inventario disponible.</li>}
        </ul>
      )}
      {invalid && <small className="inventory-location-error" id={`${id}-error`}>Elige una ubicación de la lista.</small>}
    </div>
  );
}
