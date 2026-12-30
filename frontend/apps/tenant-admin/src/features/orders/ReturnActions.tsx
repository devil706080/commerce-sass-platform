import { InspectionForm } from "./InspectionForm";
import { inventoryApi } from "@/lib/inventory";
import { useEffect, useState } from "react";
import { requestStatus, type OrderRequest } from "../../../../../packages/ui/order-requests";
import styles from "./returns.module.css";

type Props = {
  item: OrderRequest;
  line?: { sku: string; name: string; product_id: string; quantity: number };
  currency: string;
  disabled: boolean;
  submit: (body: object) => Promise<void>;
};

export function ReturnActions({ item, line, currency, disabled, submit }: Props) {
  const [error, setError] = useState("");
  const { stage, kind, sku } = item;
  const waiting = stage === "WAITING_STOCK";
  const replacement = kind === "replacement";
  const [available, setAvailable] = useState<number>();
  const [confirmRefund, setConfirmRefund] = useState(false);
  useEffect(() => {
    if (!line) return;
    let active = true;
    if (replacement && (waiting || stage === "INSPECTED")) {
      inventoryApi.stockItems(sku).then(items => {
        if (active) setAvailable(items.find(row => row.product_id === line.product_id && row.sku === sku)?.available);
      }).catch(() => { if (active) setAvailable(undefined); });
    }
    return () => { active = false; };
  }, [line, replacement, sku, stage, waiting]);
  if (!stage) return <p><strong>{kind.replaceAll("_", " ")} ({sku})</strong> {item.message}</p>;

  async function save(target: string, fields = {}) {
    setError("");
    try { await submit({ sku, stage: target, ...fields }); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Refresh and try again."); }
  }

  return <section className={styles.panel} aria-label={kind + " for " + sku}>
    <header><strong>{replacement ? "Replacement" : "Return"} &middot; {line?.name || sku} ({line?.quantity ?? "-"})</strong>
      <span>{requestStatus(item)}</span></header>
    <p>{item.message}</p>
    {item.reason && <p>Reason for decline &middot; {item.reason}</p>}
    {item.disposition && <p>{item.disposition === "HOLD" ? "Keep out of sellable stock" :
      stage === "COMPLETED" || stage === "REFUND_REQUESTED" ? "Restocked" : "Approved for restocking"}</p>}
    {item.replacement_id && <p>Replacement order &middot; {item.replacement_id}</p>}
    {stage === "REQUESTED" && <form onSubmit={event => {
      event.preventDefault();
      const reason = new FormData(event.currentTarget).get("reason");
      void save("REJECTED", { reason });
    }}>
      <button disabled={disabled} type="button" onClick={() => void save("APPROVED")}>Approve pickup</button>
      <input name="reason" aria-label="Reason for declining" placeholder="Reason shown to customer" required maxLength={400}/>
      <button disabled={disabled} type="submit">Decline</button>
    </form>}
    {stage === "APPROVED" && <button disabled={disabled} onClick={() => void save("PICKED_UP")}>Confirm pickup</button>}
    {stage === "PICKED_UP" && <button disabled={disabled} onClick={() => void save("RECEIVED")}>Confirm warehouse receipt</button>}
    {stage === "RECEIVED" && line && <InspectionForm line={line} disabled={disabled}
      submit={disposition => void save("INSPECTED", { disposition })}/>}
    {(stage === "INSPECTED" || waiting) && <>
      {replacement && line && <div className={styles.preview}>
        <span>Units needed<b>{line.quantity}</b></span>
        <span>Customer pays<b>{new Intl.NumberFormat(undefined, {style:"currency", currency}).format(0)}</b></span>
        <span>Available now<b>{available ?? "Unknown"}</b></span>
        <span>Estimated after<b>{available === undefined ? "Unknown" : available < line.quantity ? "Insufficient stock" :
          available - line.quantity + (item.disposition === "RESTOCK" ? line.quantity : 0)}</b></span>
      </div>}
      <button disabled={disabled} onClick={() => void save("COMPLETED")}>
        {waiting ? "Retry replacement" : replacement ? "Create no-charge replacement" : "Complete return"}</button>
      {waiting && (confirmRefund ? <div>
        <p>This ends the replacement request. Payment must be handled separately.</p>
        <button disabled={disabled} onClick={() => void save("REFUND_REQUESTED")}>Confirm refund request</button>
        <button disabled={disabled} onClick={() => setConfirmRefund(false)}>Go back</button>
      </div> : <button disabled={disabled} onClick={() => setConfirmRefund(true)}>Request refund instead</button>)}
    </>}
    {item.refund ? <p>{item.refund.reason || (item.refund.reference
      ? "Payout reference: " + item.refund.reference : "Manage this request in Refunds.")}</p>
      : (stage === "REFUND_REQUESTED" || (stage === "COMPLETED" && item.kind === "return")) &&
        <p>No refund queued. Check cash collection and the original order amount.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
