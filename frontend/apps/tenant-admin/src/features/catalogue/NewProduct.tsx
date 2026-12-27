import { useEffect, useState, type FormEvent } from "react";
import type { Category } from "@/lib/catalogue";
import { formatPrice, minorUnits, validCurrency } from "@/lib/pricing";
import { Icon } from "@/components/Icon";
import { PharmacyFields } from "./PharmacyFields";

export type ProductForm = {
  name: string; description: string; currency: string; mrp: string; sellingPrice: string; published: boolean;
  categoryId: string; image: File | null; openingStock: string;
  trackingMode: "SIMPLE" | "BATCH_EXPIRY"; lotNumber: string; manufacturedOn: string;
  expiresOn: string; lowStockThreshold: string;
};
export const blankForm: ProductForm = {
  name: "", description: "", currency: "", mrp: "", sellingPrice: "", published: false, categoryId: "",
  image: null, openingStock: "0", trackingMode: "SIMPLE", lotNumber: "",
  manufacturedOn: "", expiresOn: "", lowStockThreshold: "5",
};


type Props = {
  form: ProductForm;
  setForm: (value: ProductForm) => void;
  categories: Category[];
  batchEnabled: boolean;
  busy: boolean;
  submit: (event: FormEvent<HTMLFormElement>) => void;
  cancel: () => void;
};

export function NewProduct({ form, setForm, categories, batchEnabled, busy, submit, cancel }: Props) {
  const [photo, setPhoto] = useState("");
  useEffect(() => {
    if (!form.image) { setPhoto(""); return; }
    const url = URL.createObjectURL(form.image);
    setPhoto(url);
    return () => URL.revokeObjectURL(url);
  }, [form.image]);
  const update = (patch: Partial<ProductForm>) => setForm({ ...form, ...patch });
  const batch = batchEnabled && form.trackingMode === "BATCH_EXPIRY";
  const mrp = minorUnits(form.mrp);
  const price = minorUnits(form.sellingPrice);
  const money = (amount: number) => validCurrency(form.currency) ? formatPrice(amount, form.currency) : (amount / 100).toFixed(2);
  const discounted = mrp !== null && price !== null && mrp > price;

  return <form className="new-product" onSubmit={submit}>
    <div className="product-steps">
      <section className="admin-card">
        <h2>Product details</h2>
        <div className="entry-grid">
          <label className="wide">Product name<input autoFocus required maxLength={255} value={form.name}
            onChange={e => update({ name: e.target.value })} /></label>
          <PharmacyFields categories={categories} categoryId={form.categoryId} onCategory={categoryId => update({ categoryId })} />
          <label className="wide photo-input">Product image
            <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
              const file = e.target.files?.[0] ?? null;
              e.target.setCustomValidity(file && file.size > 5 * 1024 * 1024 ? "Choose an image under 5 MB." : "");
              update({ image: file });
            }} /><small>JPEG, PNG or WebP up to 5 MB</small>
          </label>
          <label className="wide">Description (optional)<textarea rows={2} maxLength={2000} value={form.description}
            onChange={e => update({ description: e.target.value })} /></label>
        </div>
      </section>
      <section className="admin-card">
        <h2>Pricing</h2>
        <div className="entry-grid prices">
          <label>MRP<input required inputMode="decimal" placeholder="0.00" value={form.mrp} onChange={e => update({ mrp: e.target.value })} /></label>
          <label>Selling price<input required inputMode="decimal" placeholder="0.00" value={form.sellingPrice} onChange={e => update({ sellingPrice: e.target.value })} /></label>
          <label>Currency<input required maxLength={3} pattern="[A-Z]{3}" value={form.currency} placeholder="Code"
            onChange={e => update({ currency: e.target.value.toUpperCase() })} /></label>
        </div>
        {discounted && <p className="saving">Customer saves {money(mrp - price)} ({Math.floor((mrp - price) * 100 / mrp)}% off)</p>}
      </section>
      <section className="admin-card">
        <h2>Stock</h2>
        <div className="entry-grid">
          <label>Quantity available<input required type="number" min="0" value={form.openingStock} onChange={e => update({ openingStock: e.target.value })} />
            <small>Start at zero to add stock later.</small></label>
          {batchEnabled && <label className="batch-check"><input type="checkbox" checked={batch}
            onChange={e => update({ trackingMode: e.target.checked ? "BATCH_EXPIRY" : "SIMPLE" })} /> Track batches and expiry</label>}
          {batch && (Number(form.openingStock) > 0 ? <>
            <label>Batch number<input required maxLength={120} value={form.lotNumber} onChange={e => update({ lotNumber: e.target.value })} /></label>
            <label>Expiry date<input required type="date" value={form.expiresOn} onChange={e => update({ expiresOn: e.target.value })} /></label>
            <label>Made on (optional)<input type="date" max={form.expiresOn} value={form.manufacturedOn} onChange={e => update({ manufacturedOn: e.target.value })} /></label>
          </> : <small className="wide">Enter the batch number and expiry when you receive stock.</small>)}
        </div>
        <details><summary>Low-stock reminder</summary>
          <div className="entry-grid">
            <label>Alert me at<input type="number" min="0" required value={form.lowStockThreshold} onChange={e => update({ lowStockThreshold: e.target.value })} /></label>
          </div>
        </details>
      </section>
    </div>
    <aside className="admin-card product-preview">
      <p className="eyebrow">Storefront preview</p>
      <div className="preview-photo">{photo ? <img src={photo} alt="" /> : <Icon name="box" />}</div>
      <h2>{form.name || "Product name"}</h2>
      <small>{categories.find(c => c.id === form.categoryId)?.name}</small>
      <p>{price !== null && <strong>{money(price)}</strong>} {discounted && <del>{money(mrp)}</del>}</p>
      <label className="batch-check"><input type="checkbox" checked={form.published} onChange={e => update({ published: e.target.checked })} /> Publish to storefront</label>
      <button className="primary-button" type="submit" disabled={busy}>{busy ? "Saving..." : form.published ? "Create and publish" : "Save draft"}</button>
      <button className="secondary-button" type="button" disabled={busy} onClick={cancel}>Cancel</button>
    </aside>
  </form>;
}
