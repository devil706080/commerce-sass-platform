"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { paginate, pageSize } from "../../../../packages/ui/pagination";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { ProductImage } from "./ProductImage";
import { Icon } from "./Icon";
import { customerAccessToken, customerSession } from "@/lib/customer-session";

const cartApi = "/api/v1/cart";
let pending: Promise<unknown> = Promise.resolve();

type CartLine = { line_mrp_minor?: number | null; id: string; product_id: string; name: string; sku: string; estimated_unit_price_cents: number; quantity: number; estimated_line_total_cents: number };
type Cart = { saved_lines?: CartLine[]; mrp_total_minor?: number | null; savings_minor?: number | null; lines: CartLine[]; currency?: string; estimated_subtotal_cents: number };

function cartRequest(path = "", method = "GET", payload?: object): Promise<Cart> {
  const work = async () => {
    const customer = await customerSession();
    const headers = new Headers();
    if (customer === "ready") headers.set("Authorization", `Bearer ${await customerAccessToken()}`);
    if (payload) {
      headers.set("Content-Type", "application/json");
      headers.set("Idempotency-Key", crypto.randomUUID());
    }
    const response = await fetch(cartApi + path, {
      method, cache: "no-store", headers,
      ...(payload && { body: JSON.stringify(payload) }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not update the cart");
    return data as Cart;
  };
  const run = () => navigator.locks
    ? navigator.locks.request("store-cart", work)
    : work();
  const result = pending.then(run, run);
  pending = result.catch(() => undefined);
  return result;
}

type CartState = {
  cart: Cart | null;
  failed: boolean;
  busy: boolean;
  refresh: () => void;
  mutate: (path: string, method: string, payload?: object) => Promise<Cart>;
};
const CartContext = createContext<CartState | null>(null);

export function useStoreCart() {
  const state = useContext(CartContext);
  if (!state) throw new Error("Cart provider is missing");
  return state;
}

export function ProductCartProvider({ children, enabled }: { children: ReactNode; enabled: boolean }) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  function accept(result: Cart) {
    setCart(result);
    setFailed(false);
  }
  function refresh() {
    if (enabled) void cartRequest().then(accept, () => setFailed(true));
  }
  useEffect(() => {
    refresh();
    function visible() {
      if (document.visibilityState === "visible") refresh();
    }
    document.addEventListener("visibilitychange", visible);
    return () => document.removeEventListener("visibilitychange", visible);
  }, [enabled]);
  async function mutate(path: string, method: string, payload?: object) {
    setBusy(true);
    try {
      const updated = await cartRequest(path, method, payload);
      accept(updated);
      return updated;
    }
    finally { setBusy(false); }
  }
  return <CartContext.Provider value={{ cart, failed, busy, refresh, mutate }}>{children}</CartContext.Provider>;
}

export function CartLinks() {
  const { cart } = useStoreCart();
  const units = cart?.lines.reduce((total, line) => total + line.quantity, 0) ?? 0;
  const saved = cart?.saved_lines?.length ?? 0;
  return <>
    <Link className="icon-button cart-link" href="/wishlist" aria-label={`Wishlist, ${saved} products`}>
      <Icon name="heart" />{saved > 0 && <span aria-live="polite">{saved}</span>}
    </Link>
    <Link className="icon-button cart-link" href="/cart" aria-label={`Shopping cart, ${units} items`}>
      <Icon name="cart" />{units > 0 && <span aria-live="polite">{units}</span>}
    </Link>
  </>;
}

export function SaveProduct({ productId, name }: { productId: string; name: string }) {
  const { cart, mutate, busy, refresh, failed } = useStoreCart();
  const [error, setError] = useState("");
  const saved = cart?.saved_lines?.find(line => line.product_id === productId);
  const active = cart?.lines.find(line => line.product_id === productId);
  const label = saved ? "Remove from wishlist" : active ? "Move to wishlist" : "Add to wishlist";
  async function toggle() {
    setError("");
    if (!cart) { refresh(); return; }
    try {
      if (saved) await mutate(`/lines/${saved.id}`, "DELETE");
      else if (active) await mutate(`/lines/${active.id}`, "PATCH", { saved_for_later: true });
      else await mutate("/lines", "POST", { product_id: productId, quantity: 1, saved_for_later: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not update wishlist");
    }
  }
  return <>
    <button type="button" className={saved ? "save-product saved" : "save-product"} title={label}
      aria-label={label + ": " + name} aria-pressed={!!saved} disabled={busy || (!cart && !failed)}
      onClick={toggle}><Icon name="heart" /></button>
    {(error || (!cart && failed)) && <small className="save-message" role="alert">{error || "Wishlist unavailable. Tap heart to retry."}</small>}
  </>;
}

export function AddToCart({ productId, selectable = false }: { productId: string; selectable?: boolean }) {
  const [quantity, setQuantity] = useState(1);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const { mutate, busy } = useStoreCart();
  async function add() {
    setSaving(true); setStatus("");
    try {
      await mutate("/lines", "POST", { product_id: productId, quantity });
      setStatus("Added to cart");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not add product");
    } finally {
      setSaving(false);
    }
  }
  return <div className={selectable ? "cart-action detail-buy" : "cart-action"}>
    {selectable && <div className="cart-stepper" role="group" aria-label="Quantity">
      <button type="button" aria-label="Decrease quantity" disabled={busy || quantity <= 1}
        onClick={() => setQuantity(quantity - 1)}>&minus;</button>
      <output>{quantity}</output>
      <button type="button" aria-label="Increase quantity" disabled={busy || quantity >= 1000}
        onClick={() => setQuantity(quantity + 1)}>+</button>
    </div>}
    <button type="button" className="product-action" disabled={busy || saving} onClick={add}>
      <Icon name="cart" />{saving ? "Adding…" : "Add to cart"}
    </button>
    <span role="status" className={status === "Added to cart" ? "sr-only" : undefined}>{status}</span>
  </div>;
}

function listHref(saved: boolean, page: number) {
  const path = saved ? "/wishlist" : "/cart";
  return page > 1 ? path + "?page=" + page : path;
}

export function CartContents({ checkoutEnabled = false, saved = false }: { checkoutEnabled?: boolean; saved?: boolean }) {
  const { cart, mutate, failed, refresh, busy: saving } = useStoreCart();
  const router = useRouter();
  const lines = saved ? cart?.saved_lines ?? [] : cart?.lines ?? [];
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const requested = Number(useSearchParams().get("page") ?? 1);
  const { page, pages, start, end, numbers, rows } = paginate(lines, requested);

  function go(next: number) {
    window.history.pushState(null, "", listHref(saved, next));
    window.scrollTo({ top: 0 });
  }

  async function change(id: string, update?: { quantity: number } | { saved_for_later: boolean }) {
    setError(""); setNotice("");
    try {
      const result = await mutate(`/lines/${id}`, update ? "PATCH" : "DELETE", update);
      if (update && "saved_for_later" in update) {
        const destination = update.saved_for_later ? result.saved_lines ?? [] : result.lines;
        const index = destination.findIndex(line => line.id === id);
        const target = listHref(update.saved_for_later, Math.floor(Math.max(index, 0) / pageSize) + 1);
        router.push(index > 0 ? target + "#line-" + id : target);
      } else if (!update) {
        const remaining = saved ? result.saved_lines ?? [] : result.lines;
        const next = paginate(remaining, page).page;
        if (next !== page) {
          window.history.replaceState(null, "", listHref(saved, next));
          window.scrollTo({ top: 0 });
        }
      }
      setNotice(!update ? "Item removed." : "quantity" in update ? "Quantity updated." :
        update.saved_for_later ? "Item saved for later." : "Item moved to cart.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not update the cart");
    }
  }
  const money = (amount: number) => cart?.currency
    ? new Intl.NumberFormat(undefined, { style: "currency", currency: cart.currency }).format(amount / 100)
    : "";
  const count = cart?.lines.reduce((total, line) => total + line.quantity, 0) ?? 0;
  return <>
    <p role="status" className="sr-only">{notice}</p>
    {error && <div role="alert" className="cart-error">{error}</div>}
    {failed && <div role="alert" className="cart-error">Could not refresh your items. <button onClick={refresh}>Try again</button></div>}
    {!cart && !failed && <p role="status">Loading your items&hellip;</p>}
    {cart && !lines.length && <div className="cart-empty">
      <span className="cart-symbol"><Icon name={saved ? "heart" : "bag"} /></span>
      <h2>{saved ? "Your wishlist is empty" : "Your cart is empty"}</h2>
      <p>{saved ? "Tap the heart on a product to save it here." : "Find a product you need and add it to your cart."}</p>
      <Link className="button button-primary" href="/products">Browse products <Icon name="arrow" /></Link>
    </div>}
    {cart && lines.length > 0 && <div className={saved ? "wishlist-layout" : "cart-layout"}>
      <div className="cart-items">
          <ul className="cart-lines">{rows.map(line => <li key={line.id} id={`line-${line.id}`}>
          <Link className="cart-photo" href={`/products/${line.product_id}`} aria-label={`View ${line.name}`}>
            <ProductImage id={line.product_id} name={line.name} />
          </Link>
          <div className="cart-description">
            <h3><Link href={`/products/${line.product_id}`}>{line.name}</Link></h3>
            <small>{money(line.estimated_unit_price_cents)} each</small>
          </div>
          <div className="cart-line-price"><strong>{money(line.estimated_line_total_cents)}</strong>
            {line.line_mrp_minor != null && line.line_mrp_minor > line.estimated_line_total_cents &&
              <del aria-label="Maximum retail price">{money(line.line_mrp_minor)}</del>}
          </div>
          <div className="cart-controls">
            {!saved && <div className="cart-stepper" role="group" aria-label={`Quantity for ${line.name}`}>
              <button type="button" aria-label={`Decrease quantity of ${line.name}`} disabled={saving || line.quantity <= 1}
                onClick={() => void change(line.id, { quantity: line.quantity - 1 })}> &minus; </button>
              <output>{line.quantity}</output>
              <button type="button" aria-label={`Increase quantity of ${line.name}`} disabled={saving || line.quantity >= 1000}
                onClick={() => void change(line.id, { quantity: line.quantity + 1 })}>+</button>
            </div>}
            {saved && <small>Qty {line.quantity}</small>}
            <button type="button" disabled={saving} onClick={() => void change(line.id, { saved_for_later: !saved })}>
              {saved ? "Move to cart" : "Save for later"}
            </button>
            <button className="cart-remove" type="button" aria-label={`Remove ${line.name}`} disabled={saving}
              onClick={() => void change(line.id)}>Remove</button>
          </div>
        </li>)}</ul>
        {pages > 1 && <nav className="list-pages" aria-label={saved ? "Wishlist pages" : "Cart pages"}>
          <span aria-live="polite">{start + 1}&ndash;{end} of {lines.length}</span>
          <div>
            <button type="button" disabled={page === 1} onClick={() => go(page - 1)}>Previous</button>
            {numbers.map(number => <button type="button" key={number} aria-current={page === number ? "page" : undefined}
              aria-label={`Page ${number}`} onClick={() => go(number)}>{number}</button>)}
            <button type="button" disabled={page === pages} onClick={() => go(page + 1)}>Next</button>
          </div>
        </nav>}
      </div>
      {!saved && <aside className="cart-summary" aria-labelledby="cart-summary-title">
        <h2 id="cart-summary-title">Order summary</h2>
        <dl>
          <div><dt>MRP total</dt><dd>{count === 0 ? money(0) : cart.mrp_total_minor == null ? "Unavailable" : money(cart.mrp_total_minor)}</dd></div>
          <div><dt>Item savings</dt><dd className="summary-saving">{count === 0 ? money(0) : cart.savings_minor == null ? "Unavailable" :
            money(cart.savings_minor > 0 ? -cart.savings_minor : 0)}</dd></div>
          <div><dt>Subtotal ({count} {count === 1 ? "item" : "items"})</dt><dd>{money(cart.estimated_subtotal_cents)}</dd></div>
          <div><dt>Delivery</dt><dd>Awaiting quote</dd></div>
          <div className="summary-total"><dt>Total payable</dt><dd>Pending delivery quote</dd></div>
        </dl>
        <Link className="button button-primary" href={checkoutEnabled && count > 0 ? "/checkout" : "/products"}>{checkoutEnabled && count > 0 ? "Proceed to checkout" : "Continue shopping"} <Icon name="arrow" /></Link>
      </aside>}
    </div>}
  </>;
}
