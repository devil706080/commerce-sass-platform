import { ProductBadges } from "@/components/ProductCard";
import { getProductReviews, ProductReviews } from "@/components/ProductReviews";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { productAvailability } from "@/components/ProductGrid";
import { ProductGallery } from "@/components/ProductGallery";
import { AddToCart, SaveProduct } from "@/components/CartActions";
import { formatMoney, getProduct, getProductImages, mediaReference } from "@/lib/catalogue";
import { priceForProduct, PricingUnavailableError } from "@/lib/pricing";

import "./product-detail.css";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  try { const product = await getProduct((await params).id); return { title: product.name, description: product.description || "Published product details" }; }
  catch { return { title: "Product" }; }
}

export default async function ProductDetailPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<Record<string,string | undefined>> }) {
  const query = await searchParams;
  const { fromOrders } = query;
  const orderQuery = new URLSearchParams();
  if (typeof fromOrders === "string") {
    const source = new URLSearchParams(fromOrders);
    for (const key of ["order_id", "cursor", "q", "days", "unshipped"]) {
      const value = source.get(key);
      if (value) orderQuery.set(key, value);
    }
  }
  let product;
  try { product = await getProduct((await params).id); }
  catch (error) { if (error instanceof Error && error.message === "Product not found") notFound(); throw error; }
  const [price, stock, reviews, photos] = await Promise.all([
    priceForProduct(product).catch(error => {
      if (error instanceof PricingUnavailableError) return null;
      throw error;
    }),
    productAvailability(new URLSearchParams({ product_id: product.id })),
    getProductReviews(product.id, query),
    getProductImages(product.id).then(images => images
      .filter(image => mediaReference.test(image.url))
      .map(({ id, alt_text }) => ({ id, alt: alt_text || product.name }))).catch(() => []),
  ]);
  const available = stock?.[product.id];
  const shopping = process.env.STOREFRONT_CART_ENABLED === "true" && !!price && !product.prescription_required;
  const label = [product.manufacturer, product.dosage_form, product.pack_size].filter(Boolean).join(" \u00b7 ");
  const ingredients = product.ingredients?.length ? product.ingredients :
    product.composition || product.strength ? [{ name: product.composition, strength: product.strength }] : [];

  return (
    <div className="product-page shell">
      {fromOrders !== undefined && <Link className="checkout-edit" href={`/orders?${orderQuery}`}>Back to my orders</Link>}
      <nav className="breadcrumbs" aria-label="Breadcrumb"><Link href="/">Home</Link><span>/</span><Link href="/products">Catalogue</Link><span>/</span><span>{product.name}</span></nav>
      <div className="product-detail">
        <ProductGallery key={product.id} id={product.id} name={product.name} photos={photos}
          medicine={product.product_type === "medicine"}>
          {shopping && <SaveProduct productId={product.id} name={product.name} />}
        </ProductGallery>
        <div className="product-detail-copy">
          <ProductBadges product={product} offer={price?.offer_label} />
          <div>
            <h1>{product.name}</h1>
            {label && <p className="detail-meta">{label}</p>}
          </div>
          {reviews && reviews.count > 0 && reviews.average != null &&
            <a className="card-reviews" href="#reviews">
              <span aria-label={reviews.average + " out of 5 stars"}>{reviews.average.toFixed(1)} &#9733;</span>
              {reviews.count.toLocaleString()} verified {reviews.count === 1 ? "review" : "reviews"}
            </a>}
          <div className="detail-price">
            {price ? <>
              <div className="price-line">
                <strong>{formatMoney(price.selling_price_minor, price.currency, true)}</strong>
                {price.savings_minor > 0 && <del>MRP {formatMoney(price.mrp_minor, price.currency, true)}</del>}
                {price.discount_percent > 0 && <span className="discount-inline">{price.discount_percent}% off</span>}
              </div>
              <small>{price.savings_minor > 0 && <b>You save {formatMoney(price.savings_minor, price.currency, true)} &middot; </b>}
                Inclusive of applicable taxes</small>
            </> : <strong>Price unavailable</strong>}
          </div>
          {available !== undefined && <p className={available ? "stock-note" : "stock-note unavailable"}>
            {available ? "In stock" : "Out of stock"}
            {available && product.delivery_days && <> &middot; Delivery in {product.delivery_days} {product.delivery_days === 1 ? "day" : "days"}</>}
          </p>}
          {shopping && available !== false && <AddToCart key={product.id} productId={product.id} selectable />}
          <Link className="detail-back" href="/products">&larr; Continue shopping</Link>
        </div>
      </div>
      {(product.description || ingredients.length > 0) && <section className="detail-about">
        <h2>Product information</h2>
        {product.description && <p>{product.description}</p>}
        {ingredients.length > 0 && <dl>
          {ingredients.map((item, index) => <div key={index}>
            <dt>{item.name || "Strength"}</dt><dd>{item.strength}</dd>
          </div>)}
        </dl>}
      </section>}
      <ProductReviews data={reviews} query={query} />
    </div>
  );
}
