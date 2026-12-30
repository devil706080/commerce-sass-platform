"use client";
import { FormEvent, useEffect, useState } from "react";
import { customerAccessToken } from "@/lib/customer-session";

export function OrderItemRequest({orderId, sku, deadline, quantity, onSubmitted}: {orderId:string; sku:string; deadline?:string; quantity:number; onSubmitted:()=>void}) {
  const [kind,setKind] = useState("product_review");
  const [stars,setStars] = useState(0);
  const [now,setNow] = useState(Date.now);
  useEffect(() => {
    if (!deadline) return;
    const remaining = Date.parse(deadline) - Date.now();
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.min(remaining+1, 2147483647));
    return () => window.clearTimeout(timer);
  }, [deadline, now]);
  const returnOpen = Boolean(deadline && Date.parse(deadline)>now);
  const rated = kind === "product_review" || kind === "delivery_feedback";
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState("");
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    setBusy(true);
    try {
      const response = await fetch("/api/v1/orders?order_id="+orderId,{method:"POST",
        headers:{Authorization:"Bearer "+await customerAccessToken(),"Content-Type":"application/json"},
        body:JSON.stringify({sku,kind,...(rated ? {rating:stars}: {}),message:String(fields.get("message")).trim()})});
      if (!response.ok) throw new Error(response.status===409 ? "Already submitted or unavailable for this item." : "Could not submit. Please try again.");
      onSubmitted();
      form.reset(); setStars(0); setKind("product_review"); setNotice("Received. Your submission is saved with this order.");
    } catch(error) { setNotice(error instanceof Error ? error.message : "Submission failed."); }
    finally {setBusy(false);}
  }
  return <details><summary>{returnOpen ? "Feedback and returns" : "Leave feedback"}</summary><form onSubmit={submit}>
    <label>Choose an action<select name="kind" value={kind} onChange={e=>{setKind(e.target.value);setStars(0);setNotice("");}}>
    {returnOpen && <><option value="return">Request return</option><option value="replacement">Request replacement</option></>}
    <option value="product_review">Write a product review</option><option value="seller_feedback">Leave seller feedback</option>
    <option value="delivery_feedback">Leave delivery feedback</option></select></label>
    {rated && <fieldset className="feedback-stars"><legend>{kind==="product_review" ? "Product rating" : "Delivery rating"}</legend>
      {[1,2,3,4,5].map(n=><label key={n}><input type="radio" name="rating" required value={n} checked={stars===n}
        onChange={()=>setStars(n)} aria-label={n+" stars"}/><span aria-hidden="true">{n<=stars ? "\u2605" : "\u2606"}</span></label>)}</fieldset>}
    {(kind === "return" || kind === "replacement") && <small>This request covers the full order line ({quantity} units).</small>}
    {returnOpen && <small>Returns available until {new Date(deadline!).toLocaleString()}</small>}
    <label>Details<textarea required maxLength={1000} name="message"/></label>
    <button disabled={busy}>{busy ? "Submitting…" : "Submit"}</button><p role="status">{notice}</p>
  </form></details>;
}
