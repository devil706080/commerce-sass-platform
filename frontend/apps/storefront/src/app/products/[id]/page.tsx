import { ProductBadges } from "@/components/ProductCard";
import { ProductReviews } from "@/components/ProductReviews";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Icon } from "@/components/Icon";
import { ProductImage } from "@/components/ProductImage";
import { AddToCart } from "@/components/CartActions";
import { formatMoney, getProduct } from "@/lib/catalogue";
import { priceForProduct, PricingUnavailableError } from "@/lib/pricing";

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
  const details = [
    ["Manufacturer", product.manufacturer],
    ["Active ingredients", product.ingredients?.map(item => item.name + " " + item.strength).join(" / ") || product.composition],
    ["Strength", product.ingredients?.length ? null : product.strength],
    ["Estimated delivery", product.delivery_days ? product.delivery_days + (product.delivery_days === 1 ? " day" : " days") : null],
    ["Medicine form", product.dosage_form],
    ["Pack size", product.pack_size],
  ].filter(([, value]) => value);
  let price = null;
  try { price = await priceForProduct(product); }
  catch (error) { if (!(error instanceof PricingUnavailableError)) throw error; }
  return (
    <div className="product-page shell">
      {fromOrders !== undefined && <Link className="checkout-edit" href={`/orders?${orderQuery}`}>Back to my orders</Link>}
      <nav className="breadcrumbs" aria-label="Breadcrumb"><Link href="/">Home</Link><span>/</span><Link href="/products">Catalogue</Link><span>/</span><span>{product.name}</span></nav>
      <div className="product-detail">
        <div className="product-detail-art"><ProductImage id={product.id} name={product.name} medicine={product.product_type === "medicine"} eager /></div>
        <div className="product-detail-copy">
          <h1>{product.name}</h1>
          <ProductBadges product={product} offer={price?.offer_label} />
          {details.length > 0 && <dl className="medicine-details">
            {details.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
          </dl>}
          <p className="detail-description">{product.description || "Additional product information has not been published yet."}</p>
          <div className="detail-price">{price ? <><div className="price-line"><strong>{formatMoney(price.selling_price_minor, price.currency)}</strong>{price.savings_minor > 0 && <del>{formatMoney(price.mrp_minor, price.currency)}</del>}{price.discount_percent > 0 && <span className="discount-inline">{price.discount_percent}% off</span>}</div>{price.savings_minor > 0 && <span>You save {formatMoney(price.savings_minor, price.currency)}</span>}<span>Inclusive of applicable taxes</span></> : <><strong>Price unavailable</strong><span>Pricing is being prepared by this store.</span></>}</div>
          {!product.prescription_required && price && process.env.STOREFRONT_CART_ENABLED === "true" && <AddToCart productId={product.id} />}
          <div className="detail-actions"><Link href="/products" className="button button-primary">Continue shopping</Link><Link href="/login" className="button button-secondary"><Icon name="user" /> Sign in</Link></div>
        </div>
      </div>
      <ProductReviews productId={product.id} query={query}/>
    </div>
  );
}
