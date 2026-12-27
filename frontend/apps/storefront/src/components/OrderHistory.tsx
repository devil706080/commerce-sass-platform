"use client";

import { OrderItemRequest } from "./OrderItemRequest";
import { ProductImage } from "./ProductImage";
import Link from "next/link";
import { useEffect, useState } from "react";
import { customerAccessToken, customerSession } from "@/lib/customer-session";

type Order = {
  return_deadlines?: Record<string,string>; requests: {sku:string;kind:string;message:string}[]; id: string; status: string; created_at: string;
  snapshot: { subtotal_minor: number; delivery_minor: number; tax_minor: number; delivery_address?: Record<string,string>; payment_method?: string; total_minor: number; currency: string; lines: {
    product_id: string; name: string; quantity: number; sku: string; unit_price_minor: number;
  }[] };
};
type Page = { items: Order[]; next_cursor: string | null };
const stages = ["CONFIRMED", "PACKED", "OUT_FOR_DELIVERY", "DELIVERED"];
const label = (status: string) => status.toLowerCase().replaceAll("_", " ");

export function OrderHistory({ orderId, cursor, filters }: { filters: string; orderId?: string; cursor?: string }) {
  const [page, setPage] = useState<Page>();
  const [message, setMessage] = useState("Loading your orders...");
  const [guest, setGuest] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      if (await customerSession() !== "ready") {
        if (!controller.signal.aborted) setGuest(true);
        return;
      }
      const query = new URLSearchParams(orderId ? { order_id: orderId } : cursor ? { cursor } : {});
      const res = await fetch("/api/v1/orders?" + query + "&" + filters, { cache: "no-store", signal: controller.signal,
        headers: { Authorization: "Bearer " + await customerAccessToken() } });
      if (!res.ok) throw new Error(res.status === 404 ? "Order unavailable for this account." : "Could not load your orders.");
      const data: Page = await res.json();
      if (!controller.signal.aborted) setPage(data);
    }
    load().catch(error => { if (!controller.signal.aborted) setMessage(error.message); });
    return () => controller.abort();
  }, [orderId, cursor, filters, attempt]);
  if (guest) return <Link className="button button-primary" href="/login">Sign in to view your orders</Link>;
  if (!page) return <div role="status">{message} {message !== "Loading your orders..." &&
    <button onClick={() => { setMessage("Loading your orders..."); setAttempt(n => n + 1); }}>Retry</button>}</div>;
  if (!page.items.length) return <div className="checkout-panel"><h2>No matching orders</h2><Link href="/products">Browse products</Link></div>;
  return <div className="order-history">{page.items.map(order => {
    const price = (minor: number) => new Intl.NumberFormat(undefined, {
      style: "currency", currency: order.snapshot.currency,
    }).format(minor / 100);
    const listParams = new URLSearchParams(filters);
    if (cursor) listParams.set("cursor",cursor);
    const detailParams = new URLSearchParams(listParams);
    detailParams.set("order_id",order.id);
    const back = orderId ? detailParams : listParams;
    const snapshot = order.snapshot;
    const address = snapshot.delivery_address;
    return <article className="purchase-card" key={order.id}>
      <header className="purchase-meta">
        <div><small>Order placed</small><time>{new Date(order.created_at).toLocaleDateString(undefined, {dateStyle:"medium"})}</time></div>
        <div><small>Total</small><strong>{price(snapshot.total_minor)}</strong></div>
        {address?.recipient && <div><small>Ship to</small>{address.recipient}</div>}
        <div className="purchase-reference"><small>Order number</small><span>{order.id}</span>
          <div className="purchase-actions">{orderId ? <button onClick={() => window.print()}>Print order slip</button>
            : <Link href={`/orders?${detailParams}`}>View order details</Link>}</div></div>
      </header>
      {orderId && <div className="purchase-summary">
        <section><h3>Ship to</h3>{address ? <address>{[address.recipient,address.address_line,address.city,address.region,address.postal_code,address.country_code].filter(Boolean).join(", ")}</address> : "Address unavailable"}</section>
        <section><h3>Payment method</h3>{snapshot.payment_method === "COD" ? "Cash on delivery" : snapshot.payment_method || "Unavailable"}</section>
        <section><h3>Order summary</h3>{[["Items subtotal",snapshot.subtotal_minor],["Delivery",snapshot.delivery_minor],["Tax",snapshot.tax_minor],["Grand total",snapshot.total_minor]].map(([title,value])=><div className="purchase-amount" key={title}>{title}<b>{price(Number(value))}</b></div>)}</section>
      </div>}
      <div className="purchase-body"><h2>{label(order.status)}</h2>
        {snapshot.lines.map(line => {
          const productUrl = `/products/${line.product_id}?fromOrders=${encodeURIComponent(back.toString())}`;
          return <div className="purchase-line" key={line.sku}>
            <Link className="purchase-image" href={productUrl} aria-label={`View ${line.name}`}>
              <ProductImage id={line.product_id} name={line.name}/>
            </Link>
            <div className="purchase-item"><Link className="purchase-name" href={productUrl}>{line.name}</Link>
              <p>{line.quantity} &times; {price(line.unit_price_minor)} each</p>
              <strong>{price(line.quantity * line.unit_price_minor)}</strong>
            </div>
            <div className="purchase-item-actions"><Link href={productUrl}>View buying options</Link>
              {order.status === "DELIVERED" ? <OrderItemRequest orderId={order.id} sku={line.sku} deadline={order.return_deadlines?.[line.sku]}/>
                : <small>Feedback opens after delivery</small>}
            </div>
            {order.requests.filter(r=>r.sku===line.sku).map(r=><p className="purchase-submission" key={r.kind}>
              <strong>{label(r.kind)} received</strong> &mdash; {r.message}</p>)}
          </div>;
        })}
        {orderId && stages.includes(order.status) && <ol className="checkout-steps" aria-label="Delivery progress">{stages.map(stage =>
          <li key={stage} aria-current={stage === order.status ? "step" : undefined}>{label(stage)}</li>)}</ol>}

      </div>
    </article>;
  })}{page.next_cursor && <Link href={`/orders?cursor=${page.next_cursor}&${filters}`}>Older orders</Link>}</div>;
}
