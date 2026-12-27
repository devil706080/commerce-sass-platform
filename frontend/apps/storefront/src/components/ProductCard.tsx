import Link from "next/link";
import { formatMoney } from "@/lib/catalogue";
import type { CatalogueProduct, ProductPrice } from "@/lib/types";
import { Icon } from "./Icon";
import { ProductImage } from "./ProductImage";
import { AddToCart } from "./CartActions";

export function ProductCard({ product, price }: { product: CatalogueProduct; price: ProductPrice | null }) {
  const pack = [product.strength, product.dosage_form, product.pack_size].filter(Boolean).join(" \u00b7 ");
  return (
    <article className="product-card">
      <Link href={`/products/${product.id}`} className="product-art" aria-label={`View ${product.name}`}>
        <ProductImage id={product.id} name={product.name} />
        {price && price.discount_percent > 0 && <span className="discount-badge">{price.discount_percent}% off</span>}
      </Link>
      <div className="product-content">
        {price?.offer_label && <p className="offer-label">{price.offer_label}</p>}
        <h3><Link href={`/products/${product.id}`}>{product.name}</Link></h3>
        {product.manufacturer && <p className="product-maker">{product.manufacturer}</p>}
        {pack && <p className="product-pack">{pack}</p>}
        {!pack && product.description && <p className="product-description">{product.description}</p>}
        <div className="product-pricing">
          {price ? (
            <>
              <div className="price-line">
                <strong>{formatMoney(price.selling_price_minor, price.currency)}</strong>
                {price.savings_minor > 0 && <del>{formatMoney(price.mrp_minor, price.currency)}</del>}
              </div>
              {price.savings_minor > 0 && <small>Save {formatMoney(price.savings_minor, price.currency)}</small>}
            </>
          ) : (
            <><strong className="price-unavailable">Price unavailable</strong><small>Pricing is being prepared</small></>
          )}
        </div>
        {price && process.env.STOREFRONT_CART_ENABLED === "true"
          ? <AddToCart productId={product.id} />
          : <Link href={`/products/${product.id}`} className="product-action"><Icon name="bag" /> View product</Link>}
      </div>
    </article>
  );
}
