"use client";

import { useEffect, useState } from "react";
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

export function AddToCart({ productId }: { productId: string }) {
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  async function add() {
    setSaving(true); setStatus("");
    try {
      await cartRequest("/lines", "POST", { product_id: productId, quantity: 1 });
      setStatus("Added to cart");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not add product");
    } finally {
      setSaving(false);
    }
  }
  return <div className="cart-action">
    <button type="button" className="product-action" disabled={saving} onClick={add}>
      <Icon name="cart" />{saving ? "Adding…" : "Add to cart"}
    </button>
    <span role="status">{status}{status === "Added to cart" && <> &middot; <Link href="/cart">View cart</Link></>}</span>
  </div>;
}

export function CartContents({ checkoutEnabled }: { checkoutEnabled: boolean }) {
  const [cart, setCart] = useState<Cart>();
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    void cartRequest().then(setCart, () => setError("Could not load your cart. Refresh to try again."));
  }, []);

  async function change(id: string, update?: { quantity: number } | { saved_for_later: boolean }) {
    setSaving(true); setError(""); setNotice("");
    try {
      setCart(await cartRequest(`/lines/${id}`, update ? "PATCH" : "DELETE", update));
      setNotice(!update ? "Item removed." : "quantity" in update ? "Quantity updated." :
        update.saved_for_later ? "Item saved for later." : "Item moved to cart.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not update the cart");
    } finally {
      setSaving(false);
    }
  }
  const money = (amount: number) => cart?.currency
    ? new Intl.NumberFormat(undefined, { style: "currency", currency: cart.currency }).format(amount / 100)
    : "";
  const count = cart?.lines.reduce((total, line) => total + line.quantity, 0) ?? 0;
  return <>
    <p role="status" className="sr-only">{notice}</p>
    {error && <div role="alert" className="cart-error">{error}
      {!cart && <button type="button" onClick={() => window.location.reload()}>Try again</button>}
    </div>}
    {!cart && !error && <p role="status">Loading your cart&hellip;</p>}
    {cart?.lines.length === 0 && !cart.saved_lines?.length && <div className="cart-empty">
      <span className="cart-symbol"><Icon name="bag" /></span>
      <h2>Your cart is empty</h2>
      <p>Find a product you need and add it to your cart.</p>
      <Link className="button button-primary" href="/products">Browse products <Icon name="arrow" /></Link>
    </div>}
    {cart && (cart.lines.length > 0 || !!cart.saved_lines?.length) && <div className="cart-layout">
      <div className="cart-items">
        {[{ title: "Your items", lines: cart.lines, saved: false },
          { title: "Saved for later", lines: cart.saved_lines ?? [], saved: true }].map(({ title, lines, saved }) =>
          lines.length > 0 && <section key={title} aria-label={title}>
          <h2 className={saved ? "saved-title" : "sr-only"}>{title}</h2>
          <ul className="cart-lines">{lines.map(line => <li key={line.id}>
          <Link className="cart-photo" href={`/products/${line.product_id}`} aria-label={`View ${line.name}`}>
            <ProductImage id={line.product_id} name={line.name} />
          </Link>
          <div className="cart-description">
            <h3><Link href={`/products/${line.product_id}`}>{line.name}</Link></h3>
            <small>SKU {line.sku} &middot; {money(line.estimated_unit_price_cents)} each</small>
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
          </section>)}
      </div>
      <aside className="cart-summary" aria-labelledby="cart-summary-title">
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
      </aside>
    </div>}
  </>;
}
