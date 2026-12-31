"use client";

import { OrderProgress } from "@commerce-saas/ui/OrderProgress";
import { useOrderUpdates } from "@commerce-saas/ui/useOrderUpdates";
import { useEffect, useRef, useState } from "react";
import { getAccessToken } from "@/lib/keycloak";

import { cancellation, type Cancellation } from "../../../../../packages/ui/cancellation";

import type { OrderRequest } from "../../../../../packages/ui/order-requests";
import { request } from "./api";
import { OrderFilters } from "./OrderFilters";
import styles from "./orders.module.css";
import { deliveryStatuses, type DeliveryEvent } from "../../../../../packages/ui/delivery";
import { DeliveryActions } from "./DeliveryActions";
import { ReturnActions } from "./ReturnActions";

type Order = Cancellation & {
  id: string;
  created_at: string;
  delivery_attempt: number;
  delivery_history: DeliveryEvent[];
  requests?: OrderRequest[];
  cash_collected_at: string | null;
  snapshot: {
    payment_method?: "COD" | "REPLACEMENT";
    replacement_for?: string;
    customer_subject?: string;
    currency: string;
    total_minor: number;
    delivery_address?: Record<string, string>;
    lines: { product_id: string; unit_price_minor: number; name: string; sku: string; quantity: number }[];
  };
};
type Buyer = { subject: string; display_name?: string | null; email: string };
type Page = { max_attempts: number; items: Order[]; next_cursor: string | null };
const pageSize = 10;
const statuses: Record<string, string> = {
  ...deliveryStatuses,
  PENDING_PAYMENT: "Pending payment", CONFIRMED: "Confirmed", PACKED: "Packed",
  OUT_FOR_DELIVERY: "Out for delivery", DELIVERED: "Delivered", CANCEL_PENDING: "Cancellation pending",
  CANCELLED: "Cancelled",
};
const formatDate = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const formatTime = new Intl.DateTimeFormat(undefined, {hour:"numeric", minute:"2-digit"});

export function OrdersWorkspace({ orderId, onBack }: { orderId: string; onBack: () => void }) {
  const [cancelling, setCancelling] = useState("");
  const [failed, setFailed] = useState("");
  const [page, setPage] = useState<Page>();
  const [error, setError] = useState("");
  const [buyers, setBuyers] = useState(new Map<string, Buyer>());
  const [filters, setFilters] = useState("");
  const [cursors, setCursors] = useState([""]);
  const [expanded, setExpanded] = useState(orderId);
  const currentCursor = cursors[cursors.length - 1];
  const [busy, setBusy] = useState(false);

  const version = useRef(0);
  useOrderUpdates(() => {
    if (page && !busy && !cancelling) void load(currentCursor, filters, cursors, true);
  });

  async function load(cursor = currentCursor, query = filters, history = cursors, silent = false) {
    const current = ++version.current;
    if (!silent) {
      setBusy(true);
      setError("");
    }
    try {
      const params = new URLSearchParams(query);
      params.set("limit", String(pageSize));
      if (orderId) params.set("order_id", orderId);
      if (cursor) params.set("cursor", cursor);
      const data = await request<Page>("?" + params);
      if (current !== version.current) return;
      if (!silent) setBuyers(new Map());
      setPage(data);
      setFilters(query);
      setCursors(history);
      if (query !== filters || cursor !== currentCursor) setExpanded("");
    }
    catch (cause) { if (!silent && current === version.current) setError(cause instanceof Error ? cause.message : "Unable to load orders."); }
    finally { if (!silent) setBusy(false); }
  }
  useEffect(() => { void load(); }, []);

  useEffect(() => {
    const subjects = [...new Set(page?.items.map(item => item.snapshot.customer_subject).filter(Boolean))];
    if (!subjects.length) return;
    const controller = new AbortController();
    async function resolveBuyers() {
      const response = await fetch("/api/tenant/identity/api/v1/customers/lookup", {
        method: "POST", cache: "no-store", signal: controller.signal,
        headers: { Authorization: "Bearer " + await getAccessToken(), "Content-Type": "application/json" },
        body: JSON.stringify(subjects),
      });
      if (!response.ok) return;
      const records: Buyer[] = await response.json();
      if (!controller.signal.aborted) setBuyers(new Map(records.map(record => [record.subject, record])));
    }
    // Orders remain usable when an older customer account cannot be resolved.
    void resolveBuyers().catch(() => { if (!controller.signal.aborted) setBuyers(new Map()); });
    return () => controller.abort();
  }, [page]);

  async function submit(path: string, body: object) {
    version.current++;
    setBusy(true);
    setError("");
    try {
      await request(path, body);
      await load();
    } finally { setBusy(false); }
  }

  function update(order: Order, status?: string) {
    const action = status ? "fulfilment" : "collect-cash";
    void submit(`/${order.id}/${action}`, status ? { status, attempt: order.delivery_attempt } : {})
      .catch(cause => setError(cause.message));
  }

  const disabled = busy || !!cancelling;
  const start = (cursors.length - 1) * pageSize;
  return <section className={styles.workspace} aria-busy={disabled}>
    {orderId ? <button className="table-action" onClick={onBack} disabled={disabled}>&larr; All orders</button> :
    <OrderFilters statuses={statuses} disabled={disabled} onError={setError}
      onApply={query => void load("", query, [""])}/>}
    <div className={styles.toolbar}>
      <strong aria-live="polite">{page?.items.length ? `Orders ${start+1} - ${start+page.items.length}` : "Orders"}</strong>
      {!orderId && <span>Newest first</span>}
      {page && <details className={styles.policy}>
        <summary>Delivery attempts &middot; {page.max_attempts}</summary>
        <form onSubmit={event => {
          event.preventDefault();
          const max_attempts = Number(new FormData(event.currentTarget).get("limit"));
          const details = event.currentTarget.closest("details");
          void submit("/delivery-policy", { max_attempts })
            .then(() => details?.removeAttribute("open")).catch(cause => setError(cause.message));
        }}>
          <label>Maximum attempts per shipment
            <input type="number" name="limit" required min={1} max={10} defaultValue={page.max_attempts}/>
          </label>
          <button disabled={disabled}>Save limit</button>
        </form>
      </details>}
      {error && <button type="button" disabled={disabled} onClick={() => void load()}>Retry</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {!page && busy && <p role="status">Loading orders...</p>}
    {page?.items.length === 0 && <p>{orderId ? "This order is unavailable." : "No orders found. Try another date range or clear the filters."}</p>}
    <div className={styles.list}>
    <div className={styles.head}><span>Order / Date</span><span>Customer</span><span>Items</span><span>Status</span><span>Total</span></div>
    {page?.items.map(order => {
      const { eligible, pending, notice } = cancellation(order);
      const cod = order.snapshot.payment_method === "COD";
      const address = order.snapshot.delivery_address;
      const placed = new Date(order.created_at);
      const open = expanded === order.id;
      const lines = order.snapshot.lines;
      const buyer = buyers.get(order.snapshot.customer_subject || "");
      const recipient = address?.recipient;
      const customer = buyer?.display_name?.trim() || buyer?.email;
      const location = [address?.city, address?.postal_code].filter(Boolean).join(" ");
      const money = (minor: number) => new Intl.NumberFormat(undefined, {
        style: "currency", currency: order.snapshot.currency,
      }).format(minor / 100);
      const active = order.requests?.find(r => r.stage && !["REJECTED","COMPLETED"].includes(r.stage));
      return <article key={order.id}>
        <button type="button" className={styles.row} aria-expanded={open}
          onClick={() => setExpanded(open ? "" : order.id)}>
          <span className={styles.reference}><b>#{order.id.slice(0,8).toUpperCase()}</b>
            <small>{formatDate.format(placed)} &middot; {formatTime.format(placed)}</small></span>
          <span className={styles.recipient}><b>{customer || (recipient ? `Ship to ${recipient}` : "Account unavailable")}</b>
            <small>{customer && recipient && recipient !== customer ? `Ship to ${recipient}` : location}</small></span>
          <span className={styles.items}><b>{lines[0]?.name}</b><small>{lines.reduce((n,l)=>n+l.quantity,0)} units
            {lines.length>1 && ` across ${lines.length} products`}</small></span>
          <span className={styles.state}><span data-status={order.status}>{statuses[order.status] || order.status}</span>
            {active && <small>{active.stage === "WAITING_STOCK" ? "Awaiting stock" : active.stage === "REFUND_REQUESTED" ? "Refund requested" : active.kind === "replacement" ? "Replacement request" : "Return request"}</small>}</span>
          <span className={styles.total}><b>{money(order.snapshot.total_minor)}</b>
            <small>{cod ? order.cash_collected_at ? "Cash collected" : "COD" : order.snapshot.replacement_for ? "Replacement" : ""}</small></span>
          <span aria-hidden="true" className={styles.chevron}/>
        </button>
        {open && <div className={styles.detail}>
        <OrderProgress status={order.status} disabled={disabled}
          onAdvance={cod || order.snapshot.payment_method === "REPLACEMENT"
            ? status => update(order, status) : undefined}/>
        <small>Order ID &middot; {order.id}</small>
        {buyer && <p>Ordered by <strong>{buyer.display_name || buyer.email}</strong>
          {buyer.display_name && <> &middot; {buyer.email}</>}</p>}
        {order.snapshot.replacement_for && <p>No-charge replacement for {order.snapshot.replacement_for}</p>}
        {cod && !notice && !order.status.startsWith("RTO_") && <p>{order.cash_collected_at ? "Cash collected" : "Cash due on delivery"}</p>}
        {address && <p>Ship to &middot; {[address.recipient, address.address_line, address.city, address.region,
          address.postal_code, address.country_code, address.phone].filter(Boolean).join(", ")}</p>}
        {Boolean(order.requests?.length) && <section><h3>Customer requests and feedback</h3>
          {order.requests?.map(item => <ReturnActions key={item.kind + item.sku + item.stage} item={item}
            line={lines.find(line => line.sku === item.sku)} currency={order.snapshot.currency}
            disabled={busy || !!cancelling} submit={body => submit(`/${order.id}/returns`, body)}/>)}
        </section>}
        <ul>{lines.map(line => <li key={line.sku}>{line.name} &times; {line.quantity}
          <span>{money(line.unit_price_minor * line.quantity)}</span></li>)}</ul>
        <DeliveryActions status={order.status} attempt={order.delivery_attempt} maximum={page.max_attempts}
          lines={lines} history={order.delivery_history} disabled={disabled}
          submit={body => submit(`/${order.id}/delivery`, body)}/>
        {cod && order.status === "DELIVERED" && !order.cash_collected_at &&
          <button type="button" className="table-action" disabled={busy || !!cancelling}
            onClick={() => void update(order)}>Record cash collected</button>}
        {notice && <p role="status">{notice}</p>}
        {(eligible || pending) && <details className="order-cancel" key={order.status} open={pending || failed === order.id || undefined}>
          <summary>{pending ? "Retry cancellation" : "Cancel order"}</summary>
          <form onSubmit={async event => {
            event.preventDefault();
            const reason = pending ? order.cancellation_reason : new FormData(event.currentTarget).get("reason");
            if (!reason || cancelling) return;
            version.current++;
            setCancelling(order.id);
            setFailed("");
            try {
              await request(`/${order.id}/cancel`, { reason });
            } catch { setFailed(order.id); }
            finally {
              await load(currentCursor);
              setCancelling("");
            }
          }}>
            {!pending && <select aria-label="Cancellation reason" name="reason" required defaultValue="">
              <option value="" disabled>Choose a reason</option>
              {["Customer requested", "Stock unavailable", "Delivery delay", "Other"].map(reason => <option key={reason}>{reason}</option>)}
            </select>}
            <button type="submit" disabled={busy || !!cancelling}>{cancelling === order.id ? "Cancelling..." : pending ? "Retry now" : "Confirm cancellation"}</button>
          </form>
          {failed === order.id && <p role="alert">Cancellation could not be confirmed. Check the order status and retry.</p>}
        </details>}
        </div>}
      </article>;
    })}
    </div>
    {(page?.next_cursor || start>0) && <nav className={styles.pager} aria-label="Order pages">
      <button disabled={disabled || !start} onClick={() => void load(cursors[cursors.length-2], filters, cursors.slice(0,-1))}>Previous</button>
      <span aria-current="page">Page {cursors.length}</span>
      <button disabled={disabled || !page?.next_cursor} onClick={() => {
        if (page?.next_cursor) void load(page.next_cursor, filters, [...cursors,page.next_cursor]);
      }}>Next</button>
    </nav>}
  </section>;
}
