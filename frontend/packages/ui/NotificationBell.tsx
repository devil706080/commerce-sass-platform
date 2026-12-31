"use client";

import { useEffect, useEffectEvent, useId, useRef, useState } from "react";

type Props = {
  endpoint: string;
  accessToken: () => Promise<string>;
  productsEndpoint: string;
  onOrder?: (id: string) => void;
  orderHref?: (id: string) => string;
};
type Item = {
  event_id: string;
  aggregate_id: string;
  event_type: string;
  delivered_at: string;
  occurred_at?: string;
  read_at: string | null;
  marked?: boolean;
};
type Page = { unread: number; items: Item[]; next_cursor: string | null };

const titles: Record<string, string> = {
  "order.confirmed.v1": "Order confirmed",
  "order.cancelled.v1": "Order cancelled",
  "order.replacement.v1": "Replacement order created",
  "order.packed.v1": "Order packed",
  "order.out_for_delivery.v1": "Out for delivery",
  "order.delivered.v1": "Order delivered",
  "order.delivery_failed.v1": "Delivery attempt unsuccessful",
  "order.rto_in_transit.v1": "Shipment returning to store",
  "order.rto_received.v1": "Shipment received by store",
  "order.rto_completed.v1": "Shipment return completed",
  "return.requested.v1": "Return requested",
  "return.approved.v1": "Return approved",
  "return.rejected.v1": "Return declined",
  "return.picked_up.v1": "Return picked up",
  "return.received.v1": "Returned item received",
  "return.completed.v1": "Return completed",
  "replacement.requested.v1": "Replacement requested",
  "replacement.approved.v1": "Replacement approved",
  "replacement.rejected.v1": "Replacement declined",
  "replacement.picked_up.v1": "Item picked up for replacement",
  "replacement.received.v1": "Item received for replacement",
  "replacement.waiting_stock.v1": "Replacement awaiting stock",
  "replacement.refund_requested.v1": "Replacement switched to refund review",
  "refund.requested.v1": "Refund awaiting review",
  "refund.approved.v1": "Refund approved",
  "refund.rejected.v1": "Refund declined",
  "refund.processing.v1": "Refund in progress",
  "refund.completed.v1": "Refund paid",
};

type Products = Record<string, { name: string; more: number }>;

const staffTitles: Record<string, string> = {
  "order.confirmed.v1": "New order to pack",
  "order.replacement.v1": "Replacement to pack",
  "order.delivery_failed.v1": "Review failed delivery",
  "return.requested.v1": "Review return request",
  "replacement.requested.v1": "Review replacement request",
  "refund.requested.v1": "Review refund request",
};

function notificationTitle(item: Item, staff: boolean, product?: Products[string]) {
  const title = titles[item.event_type] ?? "Order update";
  if (staff) return staffTitles[item.event_type] ?? title;
  if (product && !product.more) {
    if (item.event_type === "order.out_for_delivery.v1") return product.name + " is out for delivery";
    if (item.event_type === "order.packed.v1") return product.name + " has been packed";
    if (item.event_type === "order.delivered.v1") return product.name + " has been delivered";
  }
  return title;
}

export function NotificationBell({ endpoint, accessToken, orderHref, onOrder, productsEndpoint }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const [unread, setUnread] = useState(0);
  const [page, setPage] = useState<Page>();
  const [cursors, setCursors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const version = useRef(0);
  const history = cursors.length > 0;

  const [products, setProducts] = useState<Products>({});
  const eventIds = page?.items.map(item => item.event_id).join(",") ?? "";

  useEffect(() => {
    if (!eventIds) {
      setProducts({});
      return;
    }
    const controller = new AbortController();
    async function resolveProducts() {
      const params = new URLSearchParams();
      for (const id of eventIds.split(",")) params.append("event_id", id);
      const response = await fetch(productsEndpoint + "?" + params, {
        headers: { Authorization: "Bearer " + await accessToken() }, cache: "no-store",
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
      });
      if (!response.ok) return;
      const names: Products = await response.json();
      if (!controller.signal.aborted) setProducts(names);
    }
    // The status and order link remain usable if product lookup is unavailable.
    void resolveProducts().catch(() => {});
    return () => controller.abort();
  }, [eventIds, productsEndpoint, accessToken]);

  async function request(path: string, write = false) {
    const token = await accessToken();
    const response = await fetch(endpoint + path, {
      method: write ? "POST" : "GET", headers: { Authorization: "Bearer " + token },
      cache: "no-store", signal: AbortSignal.timeout(10000),
    });
    if (response.status === 401 || response.status === 403) {
      panel.current?.hidePopover();
      setEnabled(false);
      setPage(undefined);
      setUnread(0);
    }
    if (!response.ok) throw new Error("Inbox unavailable");
    return response.json();
  }

  const lastCount = useRef<number | undefined>(undefined);
  function updateCount(count: number) {
    if (lastCount.current !== undefined && count > lastCount.current) {
      window.dispatchEvent(new Event("orders:changed"));
    }
    lastCount.current = count;
    setUnread(count);
  }

  const poll = useEffectEvent(async (signal: AbortSignal) => {
    if (document.hidden || busy) return;
    const current = version.current;
    const open = panel.current?.matches(":popover-open");
    const recent = open && cursors.length <= 1;
    const result = await request(recent ? (history ? "?limit=10" : "?limit=5") : "/unread");
    if (signal.aborted || current !== version.current) return;
    updateCount(result.unread);
    if (recent && panel.current?.matches(":popover-open")) {
      setPage(result);
      setError(false);
    }
  });

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: number;
    let polling = false;
    let failures = 0;
    async function refresh() {
      if (polling || controller.signal.aborted) return;
      clearTimeout(timer);
      polling = true;
      try {
        await poll(controller.signal);
        failures = 0;
      } catch {
        failures = Math.min(3, failures + 1);
      } finally {
        polling = false;
        if (!controller.signal.aborted && !document.hidden) {
          timer = window.setTimeout(refresh, (8000 + Math.random() * 2000) * 2 ** failures);
        }
      }
    }
    void refresh();
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [enabled, endpoint]);

  async function load(stack: string[]) {
    const current = ++version.current;
    setBusy(true);
    setError(false);
    setCursors(stack);
    setPage(undefined);
    const params = new URLSearchParams({ limit: stack.length ? "10" : "5" });
    if (stack.length > 1) params.set("cursor", stack[stack.length - 1]);
    try {
      const result: Page = await request("?" + params);
      if (version.current === current) {
        setPage(result);
        updateCount(result.unread);
      }
    } catch { if (version.current === current) setError(true); }
    finally { if (version.current === current) setBusy(false); }
  }

  async function mark(eventId?: string) {
    if (busy) return;
    const current = ++version.current;
    setBusy(true);
    setError(false);
    try {
      const result = await request(eventId ? "/read?event_id=" + encodeURIComponent(eventId) : "/read-all", true);
      if (current !== version.current) return;
      updateCount(result.unread);
      setPage(previous => previous && ({ ...previous, items: previous.items.map(item =>
        !eventId || item.event_id === eventId ? { ...item, marked: true } : item
      ) }));
    } catch { if (current === version.current) setError(true); }
    finally { if (current === version.current) setBusy(false); }
  }

  useEffect(() => {
    function place() {
      const rect = trigger.current?.getBoundingClientRect();
      const box = panel.current;
      if (!rect || !box) return;
      const width = document.documentElement.clientWidth;
      const top = Math.max(8, Math.min(rect.bottom + 10, window.innerHeight - 360));
      box.style.top = top + "px";
      box.style.left = Math.max(8, Math.min(rect.right - box.offsetWidth, width - box.offsetWidth - 8)) + "px";
      box.style.maxHeight = "calc(100dvh - " + (top + 10) + "px)";
    }
    const box = panel.current;
    function toggle() {
      if (box?.matches(":popover-open")) {
        place();
        void load([]);
      } else {
        setPage(undefined);
      }
    }
    box?.addEventListener("toggle", toggle);
    window.addEventListener("resize", place);
    return () => {
      box?.removeEventListener("toggle", toggle);
      window.removeEventListener("resize", place);
    };
  }, []);

  if (!enabled) return null;
  return <>
    <button className="inbox-bell" ref={trigger} type="button" popoverTarget={id}
      aria-label={"Notifications, " + unread + " unread"}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 9a6 6 0 1 1 12 0c0 5 2 6 2 8H4c0-2 2-3 2-8M10 21h4M12 2v1"/>
      </svg>
      {unread > 0 && <span>{unread > 99 ? "99+" : unread}</span>}
    </button>
    <div ref={panel} id={id} popover="auto" className="inbox-panel" role="region" aria-label="Notification centre">
      <div className="inbox-heading">
        <div><strong>{history ? "Notification history" : "Notifications"}</strong>
          <small aria-live="polite">{unread} unread</small></div>
        {unread > 0 && <button disabled={busy} onClick={() => void mark()}>Mark all as read</button>}
        <button aria-label="Close notifications" popoverTarget={id} popoverTargetAction="hide">&times;</button>
      </div>
      {error && <div className="inbox-message" role="alert">Could not update notifications.
        <button onClick={() => void load(cursors)}>Retry</button></div>}
      {!page && busy && <div className="inbox-message" role="status">Loading notifications...</div>}
      {page && !page.items.length && <div className="inbox-message">
        <strong>No notifications yet</strong><small>New updates will appear here.</small>
      </div>}
      {page && page.items.length > 0 && <ul key={cursors.length}>
        {page.items.map(item => {
          const product = products[item.event_id];
          const title = notificationTitle(item, !!onOrder, product);
          const unreadItem = !item.read_at && !item.marked;
          const time = item.occurred_at ?? item.delivered_at;
          const content = <>
            <strong>{title}</strong>
            {product && !title.startsWith(product.name + " ") && <small>{product.name}
              {product.more > 0 && " + " + product.more + " more"}</small>}
            <time dateTime={time}>{new Date(time).toLocaleString(undefined,
              { dateStyle: "medium", timeStyle: "short" })}</time>
            <span>View order &rarr;</span>
          </>;
          return <li key={item.event_id} data-unread={unreadItem}>
            {onOrder ? <button className="inbox-order" type="button" onClick={() => {
              if (unreadItem) void mark(item.event_id);
              panel.current?.hidePopover();
              onOrder(item.aggregate_id);
            }}>{content}</button> :
              <a className="inbox-order" href={orderHref?.(item.aggregate_id)}>{content}</a>}
            {unreadItem && <button className="inbox-read" aria-label="Mark as read" title="Mark as read"
              disabled={busy} onClick={() => void mark(item.event_id)}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M3 12l5 5L20 5"/>
              </svg>
            </button>}
          </li>;
        })}
      </ul>}
      <div className="inbox-footer">
        {history ? <>
          <button disabled={busy} onClick={() => void load(cursors.slice(0,-1))}>{cursors.length === 1 ? "Recent" : "Previous"}</button>
          <span>Page {cursors.length}</span>
          <button disabled={busy || !page?.next_cursor} onClick={() => page?.next_cursor && void load([...cursors,page.next_cursor])}>Next</button>
        </> : <>
          <button disabled={busy} onClick={() => void load([])}>Refresh</button>
          <button disabled={busy} onClick={() => void load([""])}>View history &rarr;</button>
        </>}
      </div>
    </div>
  </>;
}
