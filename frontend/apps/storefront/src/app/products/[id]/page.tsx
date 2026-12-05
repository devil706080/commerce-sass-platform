import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Icon } from "@/components/Icon";
import { ProductImage } from "@/components/ProductImage";
import { formatMoney, getProduct } from "@/lib/catalogue";
import { priceForProduct, PricingUnavailableError } from "@/lib/pricing";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  try { const product = await getProduct((await params).id); return { title: product.name, description: product.description || "Published product details" }; }
  catch { return { title: "Product" }; }
}

export default async function ProductDetailPage({ params }: { params: Promise<{ id: string }> }) {
  let product;
  try { product = await getProduct((await params).id); }
  catch (error) { if (error instanceof Error && error.message === "Product not found") notFound(); throw error; }
  let price = null;
  try { price = await priceForProduct(product); }
  catch (error) { if (!(error instanceof PricingUnavailableError)) throw error; }
  return (
    <div className="product-page shell">
      <nav className="breadcrumbs" aria-label="Breadcrumb"><Link href="/">Home</Link><span>/</span><Link href="/products">Catalogue</Link><span>/</span><span>{product.name}</span></nav>
      <div className="product-detail">
        <div className="product-detail-art"><ProductImage id={product.id} name={product.name} eager /></div>
        <div className="product-detail-copy">
          <p className="eyebrow">PUBLISHED PRODUCT · {product.sku}</p>
          <h1>{product.name}</h1>
          {price?.offer_label && <p className="offer-label">{price.offer_label}</p>}
          <p className="detail-description">{product.description || "Additional product information has not been published yet."}</p>
          <div className="detail-price">{price ? <><div className="price-line"><strong>{formatMoney(price.selling_price_minor, price.currency)}</strong>{price.savings_minor > 0 && <del>{formatMoney(price.mrp_minor, price.currency)}</del>}{price.discount_percent > 0 && <span className="discount-inline">{price.discount_percent}% off</span>}</div>{price.savings_minor > 0 && <span>You save {formatMoney(price.savings_minor, price.currency)}</span>}<span>Inclusive of applicable taxes</span></> : <><strong>Price unavailable</strong><span>Pricing is being prepared by this store.</span></>}</div>
          <div className="notice"><Icon name="shield" /><p><strong>Availability check</strong><span>Stock and purchase actions will be enabled after the public Inventory and Cart contracts are connected.</span></p></div>
          <div className="detail-actions"><Link href="/products" className="button button-primary">Continue shopping</Link><Link href="/login" className="button button-secondary"><Icon name="user" /> Sign in</Link></div>
        </div>
      </div>
    </div>
  );
}
