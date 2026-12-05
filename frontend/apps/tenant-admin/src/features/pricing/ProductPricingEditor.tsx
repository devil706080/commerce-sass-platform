"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { formatPrice, minorUnits, OfferInput, PriceSchedule, priceInput, pricingApi, regularPrice, scheduleState, validCurrency } from "@/lib/pricing";

export function ProductPricingEditor({ productId, onChanged }: {
  productId: string;
  onChanged: (schedules: PriceSchedule[]) => void;
}) {
  const [schedules, setSchedules] = useState<PriceSchedule[]>([]);
  const [currency, setCurrency] = useState("");
  const [mrp, setMrp] = useState("");
  const [sellingPrice, setSellingPrice] = useState("");
  const [offerPrice, setOfferPrice] = useState("");
  const [label, setLabel] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [showOffer, setShowOffer] = useState(false);
  const [editingOffer, setEditingOffer] = useState<PriceSchedule | null>(null);
  const [editingRegular, setEditingRegular] = useState(false);
  const [now, setNow] = useState(() => new Date());
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const keys = useRef(new Map<string, string>());
  const inFlight = useRef(false);
  const base = regularPrice(schedules);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 15_000);
    return () => window.clearInterval(timer);
  }, []);

  function clearOffer() {
    setOfferPrice(""); setLabel(""); setStartsAt(""); setEndsAt("");
    setEditingOffer(null); setShowOffer(false);
  }

  function beginOfferEdit(offer: PriceSchedule) {
    setEditingOffer(offer); setOfferPrice(priceInput(offer.selling_price_minor));
    setLabel(offer.offer_label ?? ""); setStartsAt(localDateTime(offer.valid_from));
    setEndsAt(localDateTime(offer.valid_until!)); setError(""); setNotice(""); setShowOffer(true);
  }

  function retryKey(operation: string, input: unknown): string {
    const signature = JSON.stringify([operation, input]);
    const existing = keys.current.get(signature);
    if (existing) return existing;
    const key = crypto.randomUUID();
    keys.current.set(signature, key);
    return key;
  }

  async function refresh() {
    const next = await pricingApi.schedules(productId);
    setSchedules(next);
    onChanged(next);
    const current = regularPrice(next) ?? next.find((item) => item.price_kind === "LEGACY");
    if (current) {
      setCurrency(current.currency);
      setMrp(priceInput(current.mrp_minor));
      setSellingPrice(priceInput(current.selling_price_minor));
    }
  }

  useEffect(() => {
    let cancelled = false;
    pricingApi.schedules(productId).then((next) => {
      if (cancelled) return;
      setSchedules(next);
      const current = regularPrice(next) ?? next.find((item) => item.price_kind === "LEGACY");
      if (current) { setCurrency(current.currency); setMrp(priceInput(current.mrp_minor)); setSellingPrice(priceInput(current.selling_price_minor)); }
    }).catch((cause: unknown) => { if (!cancelled) setError(message(cause)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [productId]);

  async function perform(action: () => Promise<unknown>, success: string) {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      await action();
      keys.current.clear();
      setNotice(success);
      try { await refresh(); }
      catch { setError("Your change was saved, but the list could not refresh. Close and reopen this product to see the latest data."); }
      return true;
    } catch (cause) { setError(message(cause)); return false; }
    finally { setBusy(false); inFlight.current = false; }
  }

  async function saveRegular(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const retail = minorUnits(mrp); const selling = minorUnits(sellingPrice);
    if (!validCurrency(currency) || retail === null || selling === null || selling > retail) {
      setError("Enter a supported two-decimal currency, valid MRP and selling price no greater than MRP."); return;
    }
    const input = { product_id: productId, variant_id: null, currency, mrp_minor: retail, selling_price_minor: selling };
    if (await perform(() => pricingApi.setBasePrice(input, retryKey("regular", input)), "Regular price saved.")) setEditingRegular(false);
  }

  async function saveOffer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!base) { setError("Save a regular price first."); return; }
    const amount = minorUnits(offerPrice);
    const start = new Date(startsAt); const end = new Date(endsAt);
    if (amount === null || amount > base.selling_price_minor) { setError("Offer price must not exceed the regular selling price."); return; }
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start || end <= new Date()) {
      setError("Choose a valid offer period with an end after the start and in the future."); return;
    }
    const input: OfferInput = { product_id: productId, variant_id: null, currency: base.currency, mrp_minor: base.mrp_minor, selling_price_minor: amount, valid_from: start.toISOString(), valid_until: end.toISOString(), offer_label: label.trim() || null };
    const saved = await perform(() => editingOffer
      ? pricingApi.editOffer(editingOffer.id, input, retryKey(`edit-${editingOffer.id}`, input))
      : pricingApi.createOffer(input, retryKey("offer", input)),
    editingOffer ? "Offer updated. Previous details remain in history." : "Offer scheduled. The regular price returns automatically when it ends.");
    if (saved) clearOffer();
  }

  if (loading) return <section className="product-pricing-section" aria-busy="true">Loading product pricing...</section>;
  return <section className="product-pricing-section" aria-label="Product pricing">
    <div className="pricing-section-heading"><div><p className="eyebrow">PRODUCT PRICING</p><h3>Regular price &amp; offers</h3><p>Keep a regular selling price and add a temporary offer when you need one.</p></div></div>
    {error && <div className="banner error-banner" role="alert">{error}</div>}
    {notice && <div className="banner success-banner" role="status">{notice}</div>}
    {base && !editingRegular ? <div className="saved-regular-price"><div><span>Regular selling price</span><strong>{formatPrice(base.selling_price_minor, base.currency)}</strong><small>MRP {formatPrice(base.mrp_minor, base.currency)}</small></div><button type="button" className="secondary-button" disabled={busy} onClick={() => { setMrp(priceInput(base.mrp_minor)); setSellingPrice(priceInput(base.selling_price_minor)); setEditingRegular(true); setNotice(""); }}>Edit regular price</button></div> : <form onSubmit={saveRegular} className="admin-form product-price-form">
      <fieldset disabled={busy} className="pricing-fields">
        <legend>Regular price</legend>
        <label>Currency<input required maxLength={3} pattern="[A-Z]{3}" placeholder="Currency code" value={currency} disabled={Boolean(base)} onChange={(event) => setCurrency(event.target.value.toUpperCase())} /><small>Use the same currency as your store.</small></label>
        <label>MRP<input required inputMode="decimal" placeholder="0.00" value={mrp} onChange={(event) => setMrp(event.target.value)} /></label>
        <label>Selling price<input required inputMode="decimal" placeholder="0.00" value={sellingPrice} onChange={(event) => setSellingPrice(event.target.value)} /></label>
        <button className="primary-button" type="submit">{busy ? "Saving..." : "Save regular price"}</button>
        {base && <button className="secondary-button" type="button" onClick={() => setEditingRegular(false)}>Cancel changes</button>}
      </fieldset>
    </form>}
    <div className="offer-section-heading"><div><h4>Scheduled offers</h4><p>Times are shown in your device’s timezone.</p></div><button type="button" className="secondary-button" disabled={!base || busy} onClick={() => { if (showOffer) clearOffer(); else { clearOffer(); setShowOffer(true); setError(""); setNotice(""); } }}>{showOffer ? "Close offer form" : "Schedule an offer"}</button></div>
    {!base && <p className="form-help">Save a regular price to enable scheduled offers.</p>}
    {showOffer && base && <form onSubmit={saveOffer} className="admin-form product-price-form">
      <fieldset disabled={busy} className="pricing-fields offer-fields"><legend>{editingOffer ? "Edit offer" : "New offer"}</legend>
        <label>Offer label <em>Optional</em><input maxLength={60} placeholder="Your campaign name" value={label} onChange={(event) => setLabel(event.target.value)} /></label>
        <label>Offer price ({base.currency})<input required inputMode="decimal" value={offerPrice} onChange={(event) => setOfferPrice(event.target.value)} /><small>Regular price: {formatPrice(base.selling_price_minor, base.currency)}</small></label>
        <label>Starts at<input required type="datetime-local" value={startsAt} onChange={(event) => setStartsAt(event.target.value)} /></label>
        <label>Ends at<input required type="datetime-local" value={endsAt} onChange={(event) => setEndsAt(event.target.value)} /></label>
        <p className="form-help">{editingOffer ? "Saving replaces this offer in one operation. Changes to an active offer apply from now; previous details stay in history." : "After the end time, the regular selling price returns automatically."}</p>
        <button className="primary-button" type="submit">{busy ? "Saving..." : editingOffer ? "Save offer changes" : "Save offer"}</button>
      </fieldset>
    </form>}
    <div className="product-offer-list">{schedules.filter((item) => item.price_kind === "OFFER").map((offer) => {
      const state = scheduleState(offer, now);
      return <article key={offer.id}><div><strong>{offer.offer_label || "Scheduled offer"}</strong><span>{formatPrice(offer.selling_price_minor, offer.currency)} · {offer.stopped_at ? "Ended / replaced" : state === "ACTIVE" ? "Active" : state === "SCHEDULED" ? "Scheduled" : "Ended"}</span><small>{dateTime(offer.valid_from)} – {dateTime(offer.valid_until!)}</small></div>{state !== "ENDED" && <div className="offer-actions"><button type="button" disabled={busy} className="secondary-button" onClick={() => beginOfferEdit(offer)}>Edit offer</button><button type="button" disabled={busy} className="danger-button" onClick={() => {
        if (window.confirm("End this offer? The regular price will apply outside any other scheduled offer.")) void perform(() => pricingApi.stopOffer(offer.id, retryKey("stop", offer.id)), "Offer ended. The regular price applies now.").then((saved) => { if (saved) clearOffer(); });
      }}>{state === "SCHEDULED" ? "Cancel offer" : "End offer"}</button></div>}</article>;
    })}</div>
    <details className="price-history"><summary>Price history ({schedules.length})</summary><div className="table-wrap"><table><thead><tr><th>Type</th><th>MRP</th><th>Selling price</th><th>Effective from</th></tr></thead><tbody>{schedules.map((item) => <tr key={item.id}><td>{item.price_kind === "BASE" ? "Regular price" : item.price_kind === "OFFER" ? "Offer" : "Previous schedule"}</td><td>{formatPrice(item.mrp_minor, item.currency)}</td><td>{formatPrice(item.selling_price_minor, item.currency)}</td><td>{dateTime(item.valid_from)}</td></tr>)}</tbody></table></div></details>
  </section>;
}

function dateTime(value: string): string { return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)); }
function localDateTime(value: string): string { const date = new Date(value); return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16); }
function message(cause: unknown): string { return cause instanceof Error ? cause.message : "Unable to save pricing. Please retry."; }
