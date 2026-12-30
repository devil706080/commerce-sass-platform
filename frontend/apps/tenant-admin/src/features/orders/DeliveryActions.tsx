import { useState } from "react";
import { describeDelivery, type DeliveryEvent } from "../../../../../packages/ui/delivery";
import { InspectionForm } from "./InspectionForm";
import styles from "./returns.module.css";

type Props = {
  status: string;
  attempt: number;
  maximum: number;
  history: DeliveryEvent[];
  lines: { name: string; sku: string; product_id: string; quantity: number }[];
  disabled: boolean;
  submit: (body: object) => Promise<void>;
};

const reasons = ["Customer refused", "Customer unavailable", "Incorrect address",
  "Unable to contact customer", "Payment unavailable", "Package damaged", "Other"];

export function DeliveryActions({ status, attempt, maximum, history, lines, disabled, submit }: Props) {
  const [error, setError] = useState("");
  const remaining = lines.filter(line => !history.some(e => e.action === "INSPECT" && e.sku === line.sku));
  async function save(action: string, fields = {}) {
    setError("");
    try { await submit({ action, attempt, ...fields }); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Refresh and retry."); }
  }
  if (status !== "OUT_FOR_DELIVERY" && !history.length) return null;
  return <section className={styles.panel} aria-label="Delivery history">
    <header><strong>Delivery history</strong><span>Attempt {attempt} of {maximum}</span></header>
    {history.length > 0 && <ol className={styles.timeline}>{history.map(event =>
      <li key={event.action + event.attempt + event.sku}>
        <strong>{describeDelivery(event)}</strong>
        <time dateTime={event.recorded_at}>{new Date(event.recorded_at).toLocaleString()}</time>
      </li>)}</ol>}
    {status === "OUT_FOR_DELIVERY" && <details>
      <summary>Report failed delivery</summary>
      <form onSubmit={e => {
        e.preventDefault();
        void save("FAIL", { reason: new FormData(e.currentTarget).get("reason") });
      }}>
        <select name="reason" required aria-label="Delivery failure reason" defaultValue="">
          <option value="" disabled>Choose a reason</option>
          {reasons.map(reason => <option key={reason}>{reason}</option>)}
        </select>
        <button disabled={disabled}>Record failed attempt</button>
      </form>
    </details>}
    {status === "DELIVERY_FAILED" && <>
      {attempt < maximum ? <button disabled={disabled} onClick={() => void save("RETRY")}>Retry delivery</button>
        : <p>Attempt limit reached. Return the shipment to the warehouse.</p>}
      <button disabled={disabled} onClick={() => void save("RETURN")}>Start return to origin</button>
    </>}
    {status === "RTO_IN_TRANSIT" && <button disabled={disabled} onClick={() => void save("RECEIVE")}>
      Confirm warehouse receipt</button>}
    {status === "RTO_RECEIVED" && (remaining.length ? <>
      <p>Inspect all units of each product. Keep medicines and damaged items out of stock.</p>
      <strong>{remaining[0].name} &times; {remaining[0].quantity} &middot; {remaining.length} left to inspect</strong>
      <InspectionForm key={remaining[0].sku} line={remaining[0]} disabled={disabled}
        submit={disposition => void save("INSPECT", { sku: remaining[0].sku, disposition })}/>
    </> : <button disabled={disabled} onClick={() => void save("COMPLETE")}>Complete return to origin</button>)}
    {status === "RTO_COMPLETED" && <p>Return complete. No payment is due.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
