import "server-only";
import { getProduct, listProducts } from "./catalogue";
import { catalogueTenantContext, searchTenantContext } from "./tenant";
import type { CatalogueProduct } from "./types";

export type Filters = { q: string; category?: string; manufacturer?: string; cursor?: string };
export type Page = { products: CatalogueProduct[]; next?: string; notice?: string };
type Hits = { items: { product_id: string }[]; next_cursor: string | null };

const pageSize = 8;
const cursorPattern = /^\d{1,19}:\d{1,4}:[0-9a-f-]{36}$/i;
const offsetPattern = /^offset-(\d{1,6})$/;

export function validQuery(q: string) {
  const terms = q.match(/[\p{L}\p{N}]+/gu) ?? [];
  return q.length <= 100 && terms.length <= 12 && terms.some(term => term.length >= 2);
}

async function ranked(filters: Filters, limit: number): Promise<Hits | "expired" | null> {
  try {
    const base = process.env.SEARCH_API_INTERNAL_URL;
    if (!base) return null;
    const url = new URL("/api/v1/search/products", base);
    url.searchParams.set("limit", String(limit));
    for (const key of ["q", "category", "manufacturer", "cursor"] as const) {
      const value = filters[key];
      if (value) url.searchParams.set(key, value);
    }
    const response = await fetch(url, {
      headers: { "X-Tenant-Context": await searchTenantContext() },
      signal: AbortSignal.timeout(2500), cache: "no-store", redirect: "error",
    });
    if (response.status === 409 || response.status === 422) return "expired";
    if (!response.ok) return null;
    const hits: Hits = await response.json();
    if (!Array.isArray(hits.items) || hits.items.length > limit ||
        hits.items.some(hit => !/^[0-9a-f-]{36}$/i.test(hit.product_id)) ||
        (hits.next_cursor !== null && !cursorPattern.test(hits.next_cursor))) return null;
    return hits;
  } catch {
    return null;
  }
}

export async function discover(filters: Filters, suggestions = false): Promise<Page> {
  const { q, category, manufacturer, cursor } = filters;
  const limit = suggestions ? 5 : pageSize;
  const offset = cursor ? offsetPattern.exec(cursor) : null;
  const restart = { products: [], notice: "Results changed. Start again from the first page." };
  if (cursor && !offset && !cursorPattern.test(cursor)) return restart;
  if (q && !validQuery(q)) {
    return { products: [], notice: "Enter at least two letters or digits together and up to 12 words." };
  }
  if (q && !offset) {
    const hits = await ranked(filters, limit);
    if (hits === "expired") return restart;
    if (hits) {
      // Resolve only this page. Removed or unpublished products must disappear immediately.
      const context = hits.items.length ? await catalogueTenantContext() : undefined;
      const products = await Promise.all(hits.items.map(async ({ product_id }) => {
        try {
          const product = await getProduct(product_id, context);
          if (product.id === product_id && product.published &&
              (!manufacturer || product.manufacturer?.toLowerCase() === manufacturer.toLowerCase())) {
            return product;
          }
        } catch (error) {
          if (!(error instanceof Error && error.message === "Product not found")) throw error;
        }
      }));
      return {
        products: products.filter((p): p is CatalogueProduct => !!p),
        next: hits.next_cursor ?? undefined,
      };
    }
  }
  if (manufacturer) {
    return { products: [], notice: "Manufacturer filtering is unavailable. Clear the filter to search by name." };
  }
  const start = offset ? Number(offset[1]) : 0;
  const products = await listProducts(q || undefined, limit + 1, category, start);
  return {
    products: products.slice(0, limit),
    next: products.length > limit ? `offset-${start + limit}` : undefined,
    notice: q ? "Basic search is showing name and SKU matches only." : undefined,
  };
}
