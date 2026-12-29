"use client";

import { DeliveryFields } from "@/components/DeliveryFields";

import { emptyAddress, newAddress, normalizePhone, profileRequest, type SavedAddress } from "@/lib/profile";
import { useStoreCart } from "./CartActions";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { customerSession, customerAccessToken, signInCustomer } from "@/lib/customer-session";
import { CheckoutSummary, money, type CartEstimate, type CheckoutQuote } from "./CheckoutDetails";

const steps = ["Address", "Delivery", "Payment", "Review"];


export function CheckoutForm() {
  const { refresh } = useStoreCart();
  const attempt = useRef({ request: "", key: "" });
  const submitting = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const [status, setStatus] = useState<"loading" | "guest" | "ready" | "denied" | "error">("loading");
  const [step, setStep] = useState(0);
  const [saved, setSaved] = useState<SavedAddress[]>([]);
  const [selected, setSelected] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [address, setAddress] = useState(emptyAddress);
  const [estimate, setEstimate] = useState<CartEstimate>();
  const [quote, setQuote] = useState<CheckoutQuote>();
  const [busy, setBusy] = useState(false);
  const [confirmStarted, setConfirmStarted] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    void customerSession().then(async status => {
      if (status === "ready") {
        try {
          const profile = await profileRequest();
          if (!active) return;
          setSaved(profile.addresses);
          const primary = profile.addresses.find(item => item.is_default);
          if (primary) {
            setSelected(primary.id);
            setAddress(primary.address);
          } else {
            setAddress({ ...newAddress(), recipient: profile.name ?? "", phone: profile.phone ?? "" });
          }
        } catch { if (active) { setAddress(newAddress()); setUnavailable(true); } }
      }
      if (!active) return;
      setStatus(status);
    }).catch(() => { if (active) setStatus("error"); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (status !== "ready") return;
    const controller = new AbortController();
    void customerAccessToken().then(token => fetch("/api/v1/cart", {
      cache: "no-store", signal: controller.signal, headers: { Authorization: `Bearer ${token}` },
    }))
      .then(async response => { if (response.ok) setEstimate(await response.json()); })
      .catch(() => { /* The estimate is optional. Checkout obtains its own quote. */ });
    return () => controller.abort();
  }, [status]);

  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [step, quote?.order_id]);

  function go(next: number) { setError(""); setStep(next); }

  async function advance(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    if (step === 1 || step === 2) { go(step + 1); return; }
    const normalized = Object.fromEntries(Object.entries(address).map(([k, v]) => [k, v.trim()]));
    if (step === 0 && Object.entries(normalized).some(([k, v]) => k !== "phone" && !v)) {
      setError("Complete the delivery address before continuing."); return;
    }
    try {
      normalized.phone = normalizePhone(normalized.phone);
      if (!normalized.phone) delete normalized.phone;
    } catch { setError("Enter a phone number with 7 to 15 digits, or leave it empty."); return; }
    const body = JSON.stringify(normalized);
    const confirming = step === 3;
    if (!confirming && quote && body === attempt.current.request) { go(1); return; }
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      const token = await customerAccessToken();
      if (attempt.current.request !== body) attempt.current = { request: body, key: crypto.randomUUID() };
      if (confirming) setConfirmStarted(true);
      const response = await fetch(confirming ? `/api/v1/checkouts/${quote!.id}/confirm` : "/api/v1/checkouts", {
        method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json",
          "Idempotency-Key": attempt.current.key }, ...(confirming ? {} : { body }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Checkout is unavailable. Try again.");
      setQuote(result);
      if (result.order_id) refresh();
      if (result.stage === "FAILED") setError("Stock could not be reserved. Start a new checkout to get a fresh quote.");
      else if (!confirming) go(1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Checkout is unavailable. Try again.");
    } finally { submitting.current = false; setBusy(false); }
  }

  if (status !== "ready") return <section className="checkout-panel checkout-access">
    {status === "loading" ? <p role="status">Checking sign-in&hellip;</p> : status === "error" ?
      <p role="alert">Customer sign-in is unavailable. Refresh to try again.</p> : <>
        <h2>Sign in to check out</h2>
        <p>{status === "denied" ? "This account is not registered with this store." : "Use your customer account for this store to continue."}</p>
        <button className="button button-primary" onClick={() => void signInCustomer("/checkout").catch(() => setStatus("error"))}>{status === "denied" ? "Use another account" : "Sign in to check out"}</button>
      </>}
  </section>;

  if (quote?.order_id) return <section className="checkout-panel checkout-access" aria-live="polite">
    <h2 ref={heading} tabIndex={-1}>{quote.cod_confirmed ? "Order confirmed" : "Pending order created"}</h2>
    <Link href={`/orders?order_id=${quote.order_id}`}>Track this order</Link>
    <p>Order reference <strong>{quote.order_id}</strong></p>
    <p>{quote.cod_confirmed ? "Pay when your order arrives." : "Payment is pending. No payment has been collected."}</p>
    <Link className="button button-primary" href="/products">Continue shopping</Link>
  </section>;

  return <>
    <ol className="checkout-steps" aria-label="Checkout progress">{steps.map((label, index) =>
      <li key={label} aria-current={step === index ? "step" : undefined}>
        <button type="button" disabled={index >= step || busy || confirmStarted} onClick={() => go(index)}>
          {index + 1}. {label}
        </button>
      </li>)}</ol>
    <div className="cart-layout">
      <form className="checkout-panel" onSubmit={advance} aria-busy={busy}>
        <h2 ref={heading} tabIndex={-1} className={step === 0 ? "sr-only" : undefined}>
          {["Delivery address", "Delivery", "Payment", "Review your order"][step]}</h2>
        <fieldset disabled={busy}>
          {step === 0 && unavailable && <p role="status">Saved addresses are unavailable. Enter your delivery details below.</p>}
          {step === 0 && saved.length > 0 && <label className="address-selector">Delivery address
            <select value={selected} onChange={event => {
              const item = saved.find(entry => entry.id === event.target.value);
              setSelected(item?.id ?? "");
              setAddress(item?.address ?? newAddress());
              setQuote(undefined);
              setError("");
            }}>
              {saved.map(item => <option key={item.id} value={item.id}>
                {item.label}{item.is_default ? " (default)" : ""} - {item.address.recipient}, {item.address.address_line}, {item.address.city}
              </option>)}
              <option value="">Use a different address</option>
            </select>
            <small>Changes here apply only to this order. <Link href="/profile">Manage saved addresses</Link></small>
          </label>}
          {step === 0 && <DeliveryFields key={selected} address={address} update={next => {
            setAddress(next); setQuote(undefined); setError("");
          }} />}
          {step === 1 && quote && <><div className="checkout-option"><strong>Standard delivery</strong>
            <span>{quote.delivery_minor === 0 ? "Free" : money(quote.delivery_minor, quote.currency)}</span>
            <p>{address.address_line}, {address.city}, {address.postal_code}</p></div>
          </>}
          {step === 2 && <div className="checkout-option">
            <strong>{quote?.payment_method === "COD" ? "Cash on delivery" : "Payment pending"}</strong>
            <p>{quote?.payment_method === "COD" ? "Pay when your order arrives." : "No payment is collected at this step."}</p>
          </div>}
          {step === 3 && quote?.payment_method === "COD" && <p>Payment method &middot; Cash on delivery</p>}
          {(step === 1 || step === 3) && quote && (
            <ul className="checkout-review">{quote.lines.map((line, index) => <li key={index}>
              <span>{line.name} &times; {line.quantity}</span><strong>{money(line.line_total_minor, quote.currency)}</strong>
            </li>)}</ul>
          )}
          {step === 3 && quote && <>
            <h3>Deliver to</h3><address>{address.recipient}<br />{address.address_line}<br />
              {address.city}, {address.region} {address.postal_code}, {address.country_code}
              {address.phone && <><br />{address.phone}</>}</address>
          </>}
        </fieldset>
        {error && <p role="alert">{error}</p>}
        <div className="checkout-actions">
          <button className="button button-secondary" type="button" disabled={!step || busy || confirmStarted} onClick={() => go(step - 1)}>Back</button>
          {quote?.stage === "FAILED" ? <button type="button" className="button button-primary" onClick={() => {
            attempt.current = { request: "", key: "" }; setQuote(undefined); setConfirmStarted(false); go(0);
          }}>Start new checkout</button> : <button className="button button-primary" disabled={busy}>
            {busy ? step === 3 ? "Confirming..." : "Getting quote..." : step === 3 ? "Confirm pending order" : "Continue"}
          </button>}
        </div>
      </form>
      <CheckoutSummary quote={quote} estimate={estimate} canEditCart={!busy && !confirmStarted} />
    </div>
  </>;
}
