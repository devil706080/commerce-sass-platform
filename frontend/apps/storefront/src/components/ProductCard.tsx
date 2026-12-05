import Link from "next/link";
import { formatMoney } from "@/lib/catalogue";
import type { CatalogueProduct, ProductPrice } from "@/lib/types";
import { Icon } from "./Icon";

function initials(value: string): string {
  return value.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase();
}

export function ProductCard({ product, price }: { product: CatalogueProduct; price: ProductPrice | null }) {
  return (
    <article className="product-card">
      {price && price.discount_percent > 0 && (
        <span className="discount-badge">{price.discount_percent}% off</span>
      )}
      <Link href={`/products/${product.id}`} className="product-art" aria-label={`View ${product.name}`}>
        <span>{initials(product.name)}</span>
        <small>Health essential</small>
      </Link>
      <div className="product-content">
        <p className="eyebrow">Published product</p>
        <h3><Link href={`/products/${product.id}`}>{product.name}</Link></h3>
        <p className="product-description">{product.description || "Product information available in the full details."}</p>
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
        <p className="availability-note">Availability confirmed before checkout</p>
        <Link href={`/products/${product.id}`} className="product-action"><Icon name="bag" /> View product</Link>
      </div>
    </article>
  );
}
