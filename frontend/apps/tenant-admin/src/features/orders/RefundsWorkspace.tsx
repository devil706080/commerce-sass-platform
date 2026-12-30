"use client";

import { useEffect, useState } from "react";
import { refundStages, type RefundStage } from "../../../../../packages/ui/order-requests";
import { request } from "./api";
import { OrderFilters } from "./OrderFilters";
import styles from "./orders.module.css";

const referenceHint = "Use 3-80 characters without spaces. Start with a letter or digit. Only letters, digits, dots, slashes, hyphens and underscores are allowed.";

type Refund = {
  id: string;
  order_id: string;
  created_at: string;
  stage: RefundStage;
  product: string;
  sku: string;
  quantity: number;
  recipient: string | null;
  currency: string;
  amount_minor: number;
  mine: boolean;
  reference: string | null;
  reason: string | null;
  recorded_at: string | null;
};
type Page = { items: Refund[]; next_cursor: string | null };

export function RefundsWorkspace() {
  const [page, setPage] = useState<Page>();
  const [filters, setFilters] = useState("");
  const [history, setHistory] = useState([""]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function load(query = filters, cursors = history) {
    setBusy(true);
    setError("");
    try {
      const params = new URLSearchParams(query);
      const cursor = cursors[cursors.length - 1];
      if (cursor) params.set("cursor", cursor);
      const result = await request<Page>("/refunds?" + params);
      setPage(result);
      setFilters(query);
      setHistory(cursors);
    } catch (cause) {
      setPage(undefined);
      setError(cause instanceof Error ? cause.message : "Refresh to check refund status.");
    } finally { setBusy(false); }
  }
  useEffect(() => { void load(); }, []);

  async function update(row: Refund, stage: RefundStage, data?: FormData) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const result = await request<{ stage: RefundStage }>("/refunds/" + row.id, {
        stage, ...(data && Object.fromEntries(data)),
      });
      setNotice(row.product + " - " + refundStages[result.stage]);
      await load(filters, page?.items.length === 1 && history.length > 1 ? history.slice(0,-1) : history);
    } catch (cause) {
      setError((cause instanceof Error ? cause.message : "Update not confirmed.") +
        " Refresh to verify the record. Do not repeat a payment.");
      setBusy(false);
    }
  }

  return <section className={styles.workspace} aria-busy={busy}>
    <OrderFilters refunds statuses={refundStages} disabled={busy} onError={setError}
      onApply={query => { setNotice(""); void load(query, [""]); }}/>
    <div className={styles.toolbar}>
      <strong>Cash refunds</strong><span>Newest first &middot; Item price including tax, excluding delivery</span>
      <button disabled={busy} onClick={() => void load()}>Refresh</button>
    </div>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
    {page && <div className={styles.list}>
      {!page.items.length && <p className={styles.refund}>No refunds match this view.</p>}
      {page.items.map(row => {
        const amount = new Intl.NumberFormat(undefined, {style:"currency", currency:row.currency}).format(row.amount_minor / 100);
        return <article key={row.id + row.stage} className={styles.refund}>
          <div>
            <small>{new Date(row.created_at).toLocaleString()}</small>
            <strong>{row.product} &times; {row.quantity}</strong>
            <span>{row.recipient && row.recipient + " - "}{row.sku}</span>
            <small>Order {row.order_id}</small>
          </div>
          <div>
            <strong>{amount}</strong>
            <b data-stage={row.stage}>{refundStages[row.stage]}</b>
            {row.recorded_at && <small>{new Date(row.recorded_at).toLocaleString()}</small>}
          </div>
          <div>
            {row.stage === "PENDING" && <>
              <button disabled={busy} onClick={() => void update(row,"APPROVED")}>Approve refund</button>
              <details><summary>Decline refund</summary>
                <form onSubmit={event => {
                  event.preventDefault();
                  void update(row,"REJECTED",new FormData(event.currentTarget));
                }}>
                  <label>Reason visible to customer
                    <input name="reason" required maxLength={400} pattern=".*\S.*"/>
                  </label>
                  <button disabled={busy}>Confirm decline</button>
                </form>
              </details>
            </>}
            {row.stage === "APPROVED" && <>
              <small>Start before paying. Only you can finish this payout.</small>
              <button disabled={busy} onClick={() => void update(row,"PROCESSING")}>Start manual payout</button>
            </>}
            {row.stage === "PROCESSING" && (row.mine ?
              <form onSubmit={event => {
                event.preventDefault();
                void update(row,"COMPLETED",new FormData(event.currentTarget));
              }}>
                <small>Record an existing payment only. This form does not transfer money.</small>
                <label>Receipt reference visible to customer
                  <input required name="reference" minLength={3} maxLength={80} pattern="[a-zA-Z0-9][a-zA-Z0-9_.\/\-]{2,79}"
                    placeholder="Example: REF-12345" aria-describedby={`receipt-hint-${row.id}`}
                    onInvalid={event => {
                      const field = event.currentTarget;
                      field.setCustomValidity(field.validity.valueMissing
                        ? "Enter the reference from your payment receipt." : referenceHint);
                    }}
                    onInput={event => event.currentTarget.setCustomValidity("")}/>
                </label>
                <small id={`receipt-hint-${row.id}`}>{referenceHint} Never enter bank or card details.</small>
                <label><input type="checkbox" required/> I paid {amount} manually</label>
                <button disabled={busy}>Record payment</button>
              </form> : <span>Another staff member is handling this payout.</span>)}
            {row.reference && <span>Receipt: {row.reference}</span>}
            {row.reason && <span>Reason: {row.reason}</span>}
          </div>
        </article>;
      })}
    </div>}
    {page && (page.next_cursor || history.length > 1) && <nav className={styles.pager} aria-label="Refund pages">
      <button disabled={busy || history.length === 1} onClick={() => void load(filters, history.slice(0,-1))}>Previous</button>
      Page {history.length}
      <button disabled={busy || !page.next_cursor} onClick={() => page.next_cursor && void load(filters, [...history,page.next_cursor])}>Next</button>
    </nav>}
  </section>;
}
