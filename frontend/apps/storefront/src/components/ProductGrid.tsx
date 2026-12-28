import { checkoutTenantContext, inventoryTenantContext } from "@/lib/tenant";
import type { CatalogueProduct, ProductPrice } from "@/lib/types";
import { ProductCard } from "./ProductCard";

type ReviewSummary = { product_id: string; average: number; count: number };

async function read<T>(base: string | undefined, path: string, params: URLSearchParams, context: () => Promise<string>): Promise<T | undefined> {
  if (!base) return;
  try {
    const url = new URL(path, base);
    url.search = params.toString();
    const response = await fetch(url, {
      headers: { "X-Tenant-Context": await context() },
      cache: "no-store", signal: AbortSignal.timeout(3000),
    });
    if (response.ok) return await response.json() as T;
  } catch {
    // Each optional panel can fail independently of catalogue browsing.
    return;
  }
}

export function productAvailability(params: URLSearchParams) {
  return read<Record<string, boolean>>(process.env.INVENTORY_API_INTERNAL_URL, "/api/v1/store/availability", params, inventoryTenantContext);
}

export async function ProductGrid({ products, prices, catalogue = false }: {
  products: CatalogueProduct[];
  prices: Map<string, ProductPrice>;
  catalogue?: boolean;
}) {
  const params = new URLSearchParams();
  for (const product of products) params.append("product_id", product.id);
  const [stock, ratings] = await Promise.all([
    productAvailability(params),
    read<ReviewSummary[]>(process.env.CHECKOUT_API_INTERNAL_URL, "/api/v1/products/review-summaries", params, checkoutTenantContext),
  ]);
  const reviews = new Map(ratings?.map(review => [review.product_id, review]));
  const cards = <div className={catalogue ? "product-grid catalogue-products" : "product-grid"}>
    {products.map(product => <ProductCard key={product.id} product={product}
      price={prices.get(product.id) ?? null} available={stock?.[product.id]} review={reviews.get(product.id)} />)}
  </div>;
  return cards;
}
