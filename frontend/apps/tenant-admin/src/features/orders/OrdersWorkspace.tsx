"use client";

import { useEffect, useState } from "react";
import { getAccessToken } from "@/lib/keycloak";

type Order = {
  id: string;
  status: string;
  requests?: {sku:string;kind:string;message:string}[];
  cash_collected_at: string | null;
  snapshot: {
    payment_method?: "COD";
    currency: string;
    total_minor: number;
    delivery_address?: Record<string, string>;
    lines: { name: string; sku: string; quantity: number }[];
  };
};
type Page = { items: Order[]; next_cursor: string | null };
const url = "/api/tenant/orders/api/v1/admin/orders";
const next = {
  CONFIRMED: ["PACKED", "Mark packed"],
  PACKED: ["OUT_FOR_DELIVERY", "Mark out for delivery"],
  OUT_FOR_DELIVERY: ["DELIVERED", "Mark delivered"],
} as const;

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(url + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${await getAccessToken()}`, "Content-Type": "application/json" },
    ...(body && { body: JSON.stringify(body) }),
    cache: "no-store",
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Orders request failed.");
  return result;
}

export function OrdersWorkspace() {
  const [page, setPage] = useState<Page>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(cursor?: string) {
    setBusy(true);
    setError("");
    try { setPage(await request<Page>(cursor ? `?cursor=${encodeURIComponent(cursor)}` : "")); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load orders."); }
    finally { setBusy(false); }
  }
  useEffect(() => { void load(); }, []);

  async function update(order: Order, status?: string) {
    setBusy(true);
    setError("");
    try {
      const action = status ? "fulfilment" : "collect-cash";
      const updated = await request<Order>(`/${order.id}/${action}`, status ? { status } : {});
      setPage(current => current && { ...current, items: current.items.map(item => item.id === order.id ? updated : item) });
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to update the order."); }
    finally { setBusy(false); }
  }

  return <section aria-busy={busy}>
    <button type="button" className="table-action" disabled={busy} onClick={() => void load()}>Refresh orders</button>
    {error && <p role="alert">{error}</p>}
    {!page && busy && <p role="status">Loading orders…</p>}
    {page?.items.length === 0 && <p>No orders on this page.</p>}
    {page?.items.map(order => {
      const transition = next[order.status as keyof typeof next];
      const cod = order.snapshot.payment_method === "COD";
      const address = order.snapshot.delivery_address;
      return <details key={order.id}>
        <summary>{order.id} · {order.status.replaceAll("_", " ")} · {new Intl.NumberFormat(undefined, {
          style: "currency", currency: order.snapshot.currency,
        }).format(order.snapshot.total_minor / 100)}</summary>
        {cod && <p>{order.cash_collected_at ? "Cash collected" : "Cash due on delivery"}</p>}
        {address && <p>{[address.recipient, address.address_line, address.city, address.region,
          address.postal_code, address.country_code, address.phone].filter(Boolean).join(", ")}</p>}
        {Boolean(order.requests?.length) && <section><h3>Customer requests and feedback</h3>
          {order.requests?.map(r=><p key={r.kind+r.sku}><strong>{r.kind.replaceAll("_"," ")} ({r.sku})</strong> {r.message}</p>)}</section>}
        <ul>{order.snapshot.lines.map(line => <li key={line.sku}>{line.name} × {line.quantity}</li>)}</ul>
        {cod && transition && <button type="button" className="table-action" disabled={busy}
          onClick={() => void update(order, transition[0])}>{transition[1]}</button>}
        {cod && order.status === "DELIVERED" && !order.cash_collected_at &&
          <button type="button" className="table-action" disabled={busy}
            onClick={() => void update(order)}>Record cash collected</button>}
      </details>;
    })}
    {page?.next_cursor && <button type="button" className="table-action" disabled={busy}
      onClick={() => void load(page.next_cursor!)}>Next page</button>}
  </section>;
}
