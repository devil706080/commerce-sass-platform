"use client";

import { OrderItemRequest } from "./OrderItemRequest";
import { ProductImage } from "./ProductImage";
import Link from "next/link";
import { useEffect, useState } from "react";
import { customerAccessToken, customerSession } from "@/lib/customer-session";

import { cancellation, type Cancellation } from "../../../../packages/ui/cancellation";

import { refundStages, requestStatus, type OrderRequest } from "../../../../packages/ui/order-requests";

import { deliveryStatuses, describeDelivery, type DeliveryEvent } from "../../../../packages/ui/delivery";

type Order = Cancellation & {
  delivery_history?: DeliveryEvent[];
  return_deadlines?: Record<string,string>; requests: OrderRequest[]; id: string; created_at: string;
  snapshot: { replacement_for?: string; subtotal_minor: number; delivery_minor: number; tax_minor: number; delivery_address?: Record<string,string>; payment_method?: string; total_minor: number; currency: string; lines: {
    product_id: string; name: string; quantity: number; sku: string; unit_price_minor: number;
  }[] };
};
type Page = { items: Order[]; next_cursor: string | null };
const stages = ["CONFIRMED", "PACKED", "OUT_FOR_DELIVERY", "DELIVERED"];
const label = (status: string) => status.toLowerCase().replaceAll("_", " ");

export function OrderHistory({ orderId, cursor, filters }: { filters: string; orderId?: string; cursor?: string }) {
  const [cancelling, setCancelling] = useState("");
  const [failed, setFailed] = useState("");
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
    const { eligible, pending, notice } = cancellation(order);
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
        <section><h3>Payment method</h3>{snapshot.replacement_for ? "No charge" : snapshot.payment_method === "COD" ? "Cash on delivery" : snapshot.payment_method || "Unavailable"}</section>
        <section><h3>Order summary</h3>{[["Items subtotal",snapshot.subtotal_minor],["Delivery",snapshot.delivery_minor],["Tax",snapshot.tax_minor],["Grand total",snapshot.total_minor]].map(([title,value])=><div className="purchase-amount" key={title}>{title}<b>{price(Number(value))}</b></div>)}</section>
      </div>}
      <div className="purchase-body"><h2>{pending ? "Cancellation pending" : deliveryStatuses[order.status] || label(order.status)}</h2>
        {!!order.delivery_history?.length && <details>
          <summary>Delivery history</summary>
          <ol>{order.delivery_history.map(event => <li key={event.action + event.attempt}>
            {describeDelivery(event)} &middot; <time dateTime={event.recorded_at}>{new Date(event.recorded_at).toLocaleString()}</time>
          </li>)}</ol>
        </details>}
        {order.status.startsWith("RTO_") && <p>No payment is due for this shipment.</p>}
        {snapshot.replacement_for && <p>No-charge replacement for <Link href={`/orders?order_id=${snapshot.replacement_for}`}>original order</Link></p>}
        {snapshot.lines.map(line => {
          const requests = order.requests.filter(r => r.sku === line.sku);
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
              {order.status === "DELIVERED" ? <OrderItemRequest orderId={order.id} sku={line.sku} deadline={requests.some(r => r.stage) ? undefined : order.return_deadlines?.[line.sku]}
                quantity={line.quantity} onSubmitted={() => setAttempt(n => n + 1)}/>
                : !notice && !order.status.startsWith("RTO_") && <small>Feedback opens after delivery</small>}
            </div>
            {requests.map(r=><div className="purchase-submission" key={r.kind}>
              <strong>{label(r.kind)} &middot; {requestStatus(r)}</strong> &mdash; {r.message}
              {r.reason && <><br/>Reason for decline &middot; {r.reason}</>}
              {r.replacement_id && <> &middot; <Link href={`/orders?order_id=${r.replacement_id}`}>View replacement</Link></>}
              {r.refund && <details className="purchase-refund">
                <summary>{price(r.refund.amount_minor)} &middot; Refund history</summary>
                <ol>{r.refund.history.map(event => <li key={event.stage}>
                  <span>{refundStages[event.stage]}</span>
                  <time dateTime={event.recorded_at}>{new Date(event.recorded_at).toLocaleString()}</time>
                </li>)}</ol>
                {r.refund.reference && <p>Payout reference: {r.refund.reference}</p>}
                {r.refund.reason && <p>Reason: {r.refund.reason}</p>}
              </details>}
            </div>)}
          </div>;
        })}
        {orderId && stages.includes(order.status) && <ol className="checkout-steps" aria-label="Delivery progress">{stages.map(stage =>
          <li key={stage} aria-current={stage === order.status ? "step" : undefined}>{label(stage)}</li>)}</ol>}

        {notice && <p role="status">{notice}</p>}
        {(eligible || pending) && <details className="order-cancel" key={order.status} open={pending || failed === order.id || undefined}>
          <summary>{pending ? "Retry cancellation" : "Cancel order"}</summary>
          <form onSubmit={async event => {
            event.preventDefault();
            const reason = pending ? order.cancellation_reason : new FormData(event.currentTarget).get("reason");
            if (!reason || cancelling) return;
            setCancelling(order.id);
            setFailed("");
            try {
              const response = await fetch(`/api/v1/orders?order_id=${order.id}&action=cancel`, {
                method: "POST", body: JSON.stringify({ reason }),
                headers: { Authorization: "Bearer " + await customerAccessToken(), "Content-Type": "application/json" },
              });
              if (!response.ok) throw new Error();
            } catch { setFailed(order.id); }
            finally {
              setPage(undefined); setMessage("Loading your orders..."); setAttempt(n => n + 1);
              setCancelling("");
            }
          }}>
            {!pending && <select aria-label="Cancellation reason" name="reason" required defaultValue="">
              <option value="" disabled>Choose a reason</option>
              {["Ordered by mistake", "Change delivery address", "No longer needed", "Delivery delay", "Other"].map(reason => <option key={reason}>{reason}</option>)}
            </select>}
            <button type="submit" disabled={!!cancelling}>{cancelling === order.id ? "Cancelling..." : pending ? "Retry now" : "Confirm cancellation"}</button>
          </form>
          {failed === order.id && <p role="alert">Cancellation could not be confirmed. Check the order status and retry.</p>}
        </details>}
      </div>
    </article>;
  })}{page.next_cursor && <Link href={`/orders?cursor=${page.next_cursor}&${filters}`}>Older orders</Link>}</div>;
}
