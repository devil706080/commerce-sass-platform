import Link from "next/link";
import { formatMoney } from "@/lib/catalogue";
import type { CatalogueProduct, ProductPrice } from "@/lib/types";
import { Icon } from "./Icon";
import { ProductImage } from "./ProductImage";
import { AddToCart, SaveProduct } from "./CartActions";

export function ProductCard({ product, price, available, review }: {
  product: CatalogueProduct;
  price: ProductPrice | null;
  available?: boolean;
  review?: { count: number; average: number };
}) {
  const details = [product.manufacturer, product.pack_size]
    .filter(Boolean).join(" \u00b7 ");
  const cartEnabled = process.env.STOREFRONT_CART_ENABLED === "true";
  const medicine = product.product_type === "medicine";
  return (
    <article className="product-card">
      <Link href={`/products/${product.id}`} className="product-art" aria-label={`View ${product.name}`}>
        <ProductImage id={product.id} name={product.name} medicine={medicine} />
        {price && price.discount_percent > 0 && <span className="discount-badge">{price.discount_percent}% off</span>}
      </Link>
      {cartEnabled && price && <SaveProduct productId={product.id} name={product.name} />}
      <div className="product-content">
        <ProductBadges product={product} offer={price?.offer_label} />
        <h3><Link href={`/products/${product.id}`}>{product.name}</Link></h3>
        {(details || product.description) && <p className="card-details">{details || product.description}</p>}
        {review && review.count > 0 && <Link className="card-reviews" href={`/products/${product.id}#reviews`}>
          <span aria-label={`${review.average} out of 5 stars`}>{review.average.toFixed(1)} &#9733;</span>
          {review.count.toLocaleString("en-IN")} {review.count === 1 ? "review" : "reviews"}
        </Link>}
        <div className="product-pricing">
          {price ? (
            <>
              <div className="price-line">
                <strong>{formatMoney(price.selling_price_minor, price.currency, true)}</strong>
                {price.savings_minor > 0 && <del>{formatMoney(price.mrp_minor, price.currency, true)}</del>}
              </div>
              {price.savings_minor > 0 && <small>Save {formatMoney(price.savings_minor, price.currency, true)}</small>}
            </>
          ) : (
            <><strong className="price-unavailable">Price unavailable</strong><small>Pricing is being prepared</small></>
          )}
        </div>
        {available !== undefined && <p className={available ? "stock-note" : "stock-note unavailable"}>
          {available ? "In stock" : "Out of stock"}
          {available && product.delivery_days && <span> &middot; Delivery in {product.delivery_days} {product.delivery_days === 1 ? "day" : "days"}</span>}
        </p>}
        {!product.prescription_required && available !== false && price && cartEnabled
          ? <AddToCart productId={product.id} />
          : <Link href={`/products/${product.id}`} className="product-action"><Icon name="bag" /> View product</Link>}
      </div>
    </article>
  );
}

export function ProductBadges({ product, offer }: { product: CatalogueProduct; offer?: string | null }) {
  const source = product.recommendation_url;
  if (!product.prescription_required && !source && !offer) return null;
  return <div className="product-badges">
    {product.prescription_required && <span className="rx-badge">Rx required</span>}
    {source?.startsWith("https://") && <a className="doctor-badge" href={source} target="_blank"
      rel="noopener noreferrer" title="Open the recommendation supplied by this store">Doctor recommended</a>}
    {offer && <span className="offer-label">{offer}</span>}
  </div>;
}
