"use client";

import { usePagination } from "./Pagination";
import { FormEvent, useEffect, useState } from "react";
import { Icon } from "@/components/Icon";
import { Modal } from "@/features/operations/Modal";
import { PharmacyFields, pharmacyValues } from "./PharmacyFields";
import { ProductReturnPolicy, saveReturnPolicy } from "./ProductReturnPolicy";
import { ProductPricingEditor } from "@/features/pricing/ProductPricingEditor";
import {
  catalogueApi, Category, deleteUploadedImage, mediaAssetId,
  mediaDisplayUrl, Product, ProductImage, uploadProductImage,
} from "@/lib/catalogue";
import { idempotencyKey, inventoryApi, StockItem } from "@/lib/inventory";
import { formatPrice, hasActivePrice, minorUnits, PriceSchedule, pricingApi, regularPrice, validCurrency } from "@/lib/pricing";

import { NewProduct, blankForm, type ProductForm } from "./NewProduct";

export function ProductsWorkspace({ onOpenInventory }: { onOpenInventory: () => void }) {
  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [assignments, setAssignments] = useState<Record<string, Category[]>>({});
  const [images, setImages] = useState<Record<string, ProductImage[]>>({});
  const [stock, setStock] = useState<StockItem[]>([]);
  const [prices, setPrices] = useState<PriceSchedule[]>([]);
  const [form, setForm] = useState<ProductForm>(blankForm);
  const [creating, setCreating] = useState(false);
  const [batchEnabled, setBatchEnabled] = useState(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("All");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState<Product | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { if (error) document.querySelector(".error-banner")?.scrollIntoView({ block: "center" }); }, [error]);
  const [notice, setNotice] = useState("");

  async function load() {
    setLoading(true);
    try {
      const [detail, nextCategories, nextStock, nextPrices, preferences] = await Promise.all([
        catalogueApi.catalogueEntries(true), catalogueApi.categories(), inventoryApi.stockItems(), pricingApi.schedules(), inventoryApi.preferences(),
      ]);
      setProducts(detail.map(item => item.product)); setCategories(nextCategories); setStock(nextStock);
      setPrices(nextPrices); setBatchEnabled(preferences.batch_tracking_enabled);
      setAssignments(Object.fromEntries(detail.map((item) => [item.product.id, item.categories])));
      setImages(Object.fromEntries(detail.map((item) => [item.product.id, item.images])));
    } catch (cause) { setError(message(cause)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);

  async function execute(key: string, action: () => Promise<string>) {
    setBusy(key); setError(""); setNotice("");
    try { setNotice(await action()); }
    catch (cause) { setError(message(cause)); }
    finally { await load(); setBusy(""); }
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const mrp = minorUnits(form.mrp); const sellingPrice = minorUnits(form.sellingPrice); const opening = Number(form.openingStock || 0);
    if (!validCurrency(form.currency)) { setError("Enter the supported two-decimal currency code used by your store."); return; }
    if (mrp === null || sellingPrice === null || sellingPrice > mrp || !Number.isInteger(opening) || opening < 0) { setError("Enter valid prices, ensure selling price does not exceed MRP, and use a non-negative opening stock."); return; }
    if (form.trackingMode === "BATCH_EXPIRY" && opening > 0 && !form.lotNumber.trim()) { setError("A lot number is required for batch-tracked opening stock."); return; }
    if (form.trackingMode === "BATCH_EXPIRY" && opening > 0 && form.manufacturedOn && form.expiresOn <= form.manufacturedOn) {
      setError("Expiry must be after the manufacturing date."); return;
    }
    if (!form.name.trim()) { setError("Enter a product name."); return; }
    const createForm = event.currentTarget;
    const details = pharmacyValues(new FormData(createForm));
    if (details.prescription_required && form.published) {
      setError("Clear Publish to save a prescription product as a draft.");
      return;
    }
    await execute("create-product", async () => {
      const product = await catalogueApi.createProduct({ ...details, sku: crypto.randomUUID().replaceAll("-", "").slice(0, 16).toUpperCase(), name: form.name.trim(), description: form.description.trim() || undefined, price_cents: sellingPrice, published: false });
      setCreating(false);
      setSearch(""); setStatus("All"); setCategory("");
      setForm(blankForm);
      try {
        if (form.image) await addImage(product, form.image, 0);
      } catch (cause) {
        throw new Error(`${product.name} was saved as a draft. Check the image in Manage, then set up pricing and stock. ${message(cause)}`);
      }
      try {
        await pricingApi.setBasePrice({ product_id: product.id, variant_id: null, currency: form.currency, mrp_minor: mrp, selling_price_minor: sellingPrice });
      } catch (cause) {
        throw new Error(`${product.name} was saved as a draft, but pricing setup needs attention. Open the product's Manage editor to retry. ${message(cause)}`);
      }
      try {
        const warehouses = await inventoryApi.warehouses();
        const main = warehouses.find((warehouse) => warehouse.code === "MAIN");
        if (!main) throw new Error("Main Location is unavailable");
        const item = await inventoryApi.createStockItem({ product_id: product.id, variant_id: null, sku: product.sku, warehouse_id: main.id, low_stock_threshold: Number(form.lowStockThreshold), tracking_mode: form.trackingMode });
        if (opening > 0 && form.trackingMode === "SIMPLE") await inventoryApi.receiveSimpleStock(item.id, { quantity: opening, idempotency_key: idempotencyKey("opening-stock") });
        if (opening > 0 && form.trackingMode === "BATCH_EXPIRY") await inventoryApi.createBatch(item.id, { lot_number: form.lotNumber.trim(), quantity: opening, manufactured_on: form.manufacturedOn || undefined, expires_on: form.expiresOn || undefined, idempotency_key: idempotencyKey("opening-batch") });
      } catch (cause) {
        throw new Error(`${product.name} was saved as a draft, but inventory setup needs attention. Open Inventory to retry. ${message(cause)}`);
      }
      if (form.published) await catalogueApi.updateProduct(product.id, { published: true });
      return `${product.name} was created and inventory tracking is ready.`;
    });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!editing) return; const data = new FormData(event.currentTarget);
    await execute(`edit-${editing.id}`, async () => {
      const name = String(data.get("name")).trim();
      const published = data.get("published") === "on";
      if (published && data.has("prescription_required")) throw new Error("Clear Publish to save a prescription product as a draft.");
      if (published && !hasActivePrice(await pricingApi.schedules(editing.id))) throw new Error("Create an active price before publishing this product.");
      await catalogueApi.updateProduct(editing.id, { ...pharmacyValues(data), name, description: String(data.get("description")).trim(), published });
      try {
        await saveReturnPolicy(editing.id, data);
      } catch {
        throw new Error("Product saved. Return period could not be saved. Retry Save to finish.");
      }
      const file = data.get("image");
      if (file instanceof File && file.size) {
        try { await addImage(editing, file, (images[editing.id] ?? []).length); }
        catch (cause) { throw new Error("Details saved. Image upload failed. " + message(cause)); }
      }
      setEditing(null); return "Product changes saved.";
    });
  }

  async function remove(product: Product) {
    if (stock.some((item) => item.product_id === product.id)) { setError("Stock-tracked products cannot be deleted. Unpublish the product instead so order and inventory history remain safe."); return; }
    if (!window.confirm(`Delete ${product.name}?`)) return;
    await execute(`delete-${product.id}`, async () => { const assets = images[product.id] ?? []; await catalogueApi.deleteProduct(product.id); await Promise.all(assets.map(cleanImage)); return `${product.name} was deleted.`; });
  }
  async function removeImage(product: Product, image: ProductImage) {
    await execute(`image-${image.id}`, async () => { await catalogueApi.deleteProductImage(product.id, image.id); await cleanImage(image); return "Image removed."; });
  }
  async function addImage(product: Product, file: File, order: number) {
    const asset = await uploadProductImage(file);
    try { await catalogueApi.addProductImage(product.id, { url: asset.url, alt_text: product.name, sort_order: order }); }
    catch (cause) { await deleteUploadedImage(asset.id).catch(() => undefined); throw cause; }
  }

  function openCreator() {
    const currencies = new Set(prices.map((price) => price.currency));
    setForm({ ...blankForm, currency: currencies.size === 1 ? prices[0].currency : "" });
    setError(""); setNotice(""); setCreating(true);
  }

  const stockById = new Map(stock.map((item) => [item.product_id, item]));
  const low = (product: Product) => {
    const item = stockById.get(product.id);
    return !!item && item.available <= item.low_stock_threshold;
  };
  const filters: Record<string, (product: Product) => boolean> = {
    All: () => true, Published: (product) => product.published,
    Drafts: (product) => !product.published, "Low stock": low,
  };
  const matches = products.filter((product) => filters[status](product)
    && (!category || assignments[product.id]?.some((entry) => entry.id === category))
    && (product.name + " " + product.sku).toLowerCase().includes(search.trim().toLowerCase()));

  const { rows, navigation } = usePagination(matches, JSON.stringify([status, category, search]));
  if (loading && !creating && !editing) return <div className="loading-state">Loading products...</div>;
  return <div className="content-stack">
    {error && !editing && <div className="banner error-banner" role="alert">{error}<button onClick={() => setError("")} type="button">×</button></div>}{notice && <div className="banner success-banner" role="status">{notice}</div>}
    {creating ? <NewProduct form={form} setForm={setForm} categories={categories} batchEnabled={batchEnabled}
      busy={!!busy} submit={create} cancel={() => { setCreating(false); setError(""); }} /> :
    <section className="admin-card product-browser">
      <div className="product-tools">
        <input type="search" aria-label="Search products" placeholder="Search by product or code" value={search} onChange={e => setSearch(e.target.value)} />
        <select value={category} aria-label="Filter by category" onChange={e => setCategory(e.target.value)}>
          <option value="">All categories</option>
          {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button className="primary-button" type="button" onClick={openCreator}><Icon name="plus" />Add product</button>
      </div>
      <div className="product-tabs">{Object.entries(filters).map(([key, match]) =>
        <button key={key} type="button" aria-pressed={status === key} onClick={() => setStatus(key)}>
          {key} <b>{products.filter(match).length}</b>
        </button>)}</div>
      {!matches.length ? <p className="empty-copy">{products.length ? "No matching products. Try a different filter." : "Add your first product to get started."}</p> : <div className="product-admin-grid catalogue-list">{rows.map((product) => {
        const item = stockById.get(product.id);
        const price = regularPrice(prices.filter((entry) => entry.product_id === product.id && !entry.variant_id));
        return <article className="product-admin-card" key={product.id}>
          {images[product.id]?.[0] ? <img src={mediaDisplayUrl(images[product.id][0].url)} alt={images[product.id][0].alt_text ?? product.name} /> : <div className="product-placeholder"><Icon name="box" /></div>}
          <div className="product-card-copy"><div className="product-status-row"><span className={product.published ? "status published" : "status draft"}>{product.published ? "Published" : "Draft"}</span><span className={`stock-chip${item && item.available <= item.low_stock_threshold ? " low" : ""}`}>{item ? `${item.available} available` : "Inventory setup needed"}</span></div>
            <h3>{product.name}</h3>
            {price ? <div className="product-regular-price"><small>Regular selling price</small><strong>{formatPrice(price.selling_price_minor, price.currency)}</strong>{price.mrp_minor > price.selling_price_minor && <s>{formatPrice(price.mrp_minor, price.currency)}</s>}</div> : <span className="pricing-managed">Set a regular price in Manage</span>}
            <div className="tags">{(assignments[product.id] ?? []).map((category) => <span key={category.id}>{category.name}</span>)}</div>
            <div className="card-actions"><button className="secondary-button" onClick={() => setEditing(product)} type="button">Manage product &amp; pricing</button><button className="table-action" onClick={onOpenInventory} type="button">Add stock</button></div>
          </div>
        </article>;
      })}</div>}
      {navigation}
    </section>}
    {editing && <ProductEditor key={editing.id} error={error} product={editing} categories={categories} assigned={assignments[editing.id] ?? []} images={images[editing.id] ?? []} busy={busy} close={() => { if (!busy) { setError(""); setEditing(null); } }} save={save} remove={() => void remove(editing)} removeImage={(image) => void removeImage(editing, image)} onPricingChanged={(next) => setPrices((current) => [...current.filter((item) => item.product_id !== editing.id), ...next])} />}
  </div>;
}

function ProductEditor({ error, product, categories, assigned, images, busy, close, save, remove, removeImage, onPricingChanged }: { error: string; product: Product; categories: Category[]; assigned: Category[]; images: ProductImage[]; busy: string; close: () => void; save: (event: FormEvent<HTMLFormElement>) => void; remove: () => void; removeImage: (image: ProductImage) => void; onPricingChanged: (schedules: PriceSchedule[]) => void }) {
  const [pricing, setPricing] = useState(false);
  return <Modal title={product.name} eyebrow="PRODUCT DETAILS" close={close}>
    <div className="product-editor">
      <div className="product-tabs">
        <button type="button" aria-pressed={!pricing} onClick={() => setPricing(false)}>Details &amp; returns</button>
        <button type="button" aria-pressed={pricing} onClick={() => setPricing(true)}>Pricing &amp; offers</button>
      </div>
      {error && <div role="alert" className="banner error-banner">{error}</div>}
      <div hidden={!pricing}><ProductPricingEditor productId={product.id} onChanged={onPricingChanged} /></div>
      <div className="product-details-form" hidden={pricing}>
      <form id="edit-product" className="entry-grid" onSubmit={save}>
      <label className="wide">Product name<input name="name" required maxLength={255} pattern=".*\S.*" defaultValue={product.name} /></label>
      <PharmacyFields product={product} categories={categories} categoryId={assigned[0]?.id} />
      <label className="wide">Description<textarea name="description" defaultValue={product.description ?? ""} /></label>
      <label className="wide image-picker"><span>Add another image</span><input name="image" type="file" accept="image/jpeg,image/png,image/webp" /></label>
      {images.length > 0 && <div className="wide image-manager">{images.map((image) => <figure key={image.id}><img src={mediaDisplayUrl(image.url)} alt={image.alt_text ?? product.name} /><figcaption>{image.alt_text || "Product image"}</figcaption><button className="danger-button" type="button" onClick={() => removeImage(image)}>Remove</button></figure>)}</div>}
      <ProductReturnPolicy productId={product.id} />
      <label className="batch-check"><input name="published" type="checkbox" defaultChecked={product.published} /> Published</label>
      </form>
      <div className="product-footer">
        <button className="danger-button" disabled={!!busy} onClick={remove} type="button">Delete</button>
        <button className="secondary-button" disabled={!!busy} onClick={close} type="button">Cancel</button>
        <button className="primary-button" disabled={!!busy} form="edit-product" type="submit">{busy ? "Saving..." : "Save"}</button>
      </div>
      </div>
    </div>
  </Modal>;
}

function message(cause: unknown): string { return cause instanceof Error ? cause.message : "Product operation failed"; }
async function cleanImage(image: ProductImage): Promise<void> { const id = mediaAssetId(image.url); if (id) await deleteUploadedImage(id).catch(() => undefined); }
