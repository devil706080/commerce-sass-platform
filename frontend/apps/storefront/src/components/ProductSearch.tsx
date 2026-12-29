"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { CatalogueProduct } from "@/lib/types";
import { Icon } from "./Icon";

type Suggestion = Pick<CatalogueProduct, "id" | "name" | "manufacturer" | "pack_size">;
type Props = { variant: "header" | "catalogue"; initial?: string; category?: string };

export function ProductSearch({ variant, initial = "", category }: Props) {
  const router = useRouter();
  const id = `${variant}-search`;
  const [value, setValue] = useState(initial);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Suggestion[]>([]);
  const [active, setActive] = useState(-1);
  const [message, setMessage] = useState("");
  const query = value.trim();
  const visible = open && query.length >= 2;

  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ q: query });
        if (category) params.set("category", category);
        const response = await fetch(`/api/v1/search?${params}`, {
          signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error();
        const results: Suggestion[] = await response.json();
        if (controller.signal.aborted) return;
        setItems(results);
        setMessage(results.length ? "" : "No suggestions. Try a different name.");
      } catch {
        if (!controller.signal.aborted) setMessage("Press Search to see results.");
      }
    }, 280);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [visible, query, category]);

  function close() {
    setOpen(false);
    setActive(-1);
  }

  function choose(item: Suggestion) {
    close();
    setValue(item.name);
    router.push(`/products/${item.id}`);
  }

  return (
    <form className={`product-search ${id}`} role="search" action="/products" onSubmit={close}>
      {variant !== "header" && <Icon name="search" />}
      {category && <input type="hidden" name="category" value={category} />}
      <label className="sr-only" htmlFor={id}>Search products</label>
      <input id={id} name="q" role="combobox" autoComplete="off" maxLength={100}
        aria-expanded={visible} aria-autocomplete="list" aria-controls={visible ? id + "-list" : undefined}
        aria-activedescendant={active >= 0 ? id + active : undefined}
        placeholder={variant === "header" ? "Search medicines and essentials" : "Search by product, ingredient or manufacturer"} value={value}
        onFocus={() => setOpen(true)} onBlur={close}
        onChange={e => {
          setValue(e.target.value);
          setItems([]);
          setMessage("Searching...");
          setActive(-1);
          setOpen(true);
        }}
        onKeyDown={e => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Escape") close();
          if (e.key === "Enter" && active >= 0 && items[active]) {
            e.preventDefault();
            choose(items[active]);
          }
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
            if (!items.length) return;
            const next = e.key === "ArrowDown" ? (active + 1) % items.length :
              active <= 0 ? items.length - 1 : active - 1;
            setActive(next);
            document.getElementById(id + next)?.scrollIntoView({ block: "nearest" });
          }
        }} />
      <button type="submit" aria-label="Search">{variant === "header" ? <Icon name="search" /> : "Search"}</button>
      {visible && <div className="suggestions">
        {message && <p role="status">{message}</p>}
        <div id={id + "-list"} role="listbox" aria-label="Suggested products">
          {items.map((item, i) => (
            <div role="option" key={item.id} id={id + i} aria-selected={active === i}
              onMouseDown={e => e.preventDefault()} onClick={() => choose(item)}>
              <Icon name="search" />
              <span>{item.name}<small>{[item.manufacturer, item.pack_size].filter(Boolean).join(" \u00b7 ")}</small></span>
            </div>
          ))}
        </div>
      </div>}
    </form>
  );
}
