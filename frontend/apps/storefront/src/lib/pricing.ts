import "server-only";

import { cache } from "react";
import { pricingTenantContext } from "./tenant";
import type { CatalogueProduct, ProductPrice } from "./types";

export class PricingUnavailableError extends Error {}

function apiBase(): string {
  const value = process.env.PRICING_API_INTERNAL_URL;
  if (!value) throw new PricingUnavailableError("Pricing API is not configured");
  return value.replace(/\/$/, "");
}

export const resolveProductPrices = cache(async (productIds: string[], currency: string): Promise<ProductPrice[]> => {
  if (productIds.length === 0) return [];
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const context = await pricingTenantContext();
    const response = await fetch(`${apiBase()}/api/v1/prices/resolve`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Tenant-Context": context,
      },
      body: JSON.stringify({
        currency,
        items: productIds.map((productId) => ({ product_id: productId })),
      }),
      signal: controller.signal,
      cache: "no-store",
    });
    if (response.status === 404) return [];
    if (!response.ok) throw new PricingUnavailableError(`Pricing API returned ${response.status}`);
    return (await response.json()) as ProductPrice[];
  } catch (error) {
    if (error instanceof PricingUnavailableError) throw error;
    throw new PricingUnavailableError("Pricing API is temporarily unavailable");
  } finally {
    clearTimeout(timeout);
  }
});

export async function pricesForProducts(
  products: CatalogueProduct[],
): Promise<Map<string, ProductPrice>> {
  const prices = await resolveProductPrices(products.map((product) => product.id), "INR");
  return new Map(prices.map((price) => [price.product_id, price]));
}

export async function priceForProduct(product: CatalogueProduct): Promise<ProductPrice | null> {
  return (await pricesForProducts([product])).get(product.id) ?? null;
}
