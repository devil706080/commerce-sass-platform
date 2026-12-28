import "server-only";

import { cache } from "react";
import { catalogueTenantContext } from "./tenant";
import type { CatalogueCategory, CatalogueProduct } from "./types";

export class CatalogueUnavailableError extends Error {}

function apiBase(): string {
  const value = process.env.CATALOGUE_API_INTERNAL_URL;
  if (!value) throw new CatalogueUnavailableError("Catalogue API is not configured");
  return value.replace(/\/$/, "");
}

const cachedRequest = cache(async (path: string, productLookup: boolean, context?: string): Promise<unknown> => {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const tenantContext = context ?? await catalogueTenantContext();
    const response = await fetch(`${apiBase()}${path}`, {
      headers: {
        Accept: "application/json",
        "X-Tenant-Context": tenantContext,
      },
      signal: controller.signal,
      cache: "no-store",
    });
    if (!response.ok) {
      if (productLookup && response.status === 404) throw new Error("Product not found");
      throw new CatalogueUnavailableError(`Catalogue API returned ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    if (
      error instanceof CatalogueUnavailableError ||
      (error instanceof Error && error.message === "Product not found")
    ) {
      throw error;
    }
    throw new CatalogueUnavailableError("Catalogue API is temporarily unavailable");
  } finally {
    clearTimeout(timeout);
  }
});

async function request<T>(path: string, productLookup = false): Promise<T> {
  return (await cachedRequest(path, productLookup)) as T;
}

export async function listProducts(
  search?: string,
  limit = 20,
  category?: string,
  offset = 0,
): Promise<CatalogueProduct[]> {
  const params = new URLSearchParams({
    limit: String(Math.min(Math.max(limit, 1), 100)),
    offset: String(offset),
  });
  if (search?.trim()) params.set("search", search.trim().slice(0, 100));
  if (category && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(category)) {
    params.set("category", category);
  }
  return request<CatalogueProduct[]>(`/api/v1/store/products?${params.toString()}`);
}

export async function listCategories(): Promise<CatalogueCategory[]> {
  return request<CatalogueCategory[]>("/api/v1/store/categories");
}

export async function getProduct(id: string, context?: string): Promise<CatalogueProduct> {
  if (!/^[0-9a-f-]{36}$/i.test(id)) throw new Error("Product not found");
  return await cachedRequest(`/api/v1/store/products/${encodeURIComponent(id)}`, true, context) as CatalogueProduct;
}

export function formatMoney(cents: number, currency = "INR", compact = false): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    ...(compact && cents % 100 === 0 ? { minimumFractionDigits: 0 } : {}),
    maximumFractionDigits: 2,
  }).format(cents / 100);
}

export const mediaReference = /^\/api\/v1\/media\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\/content$/i;

type ProductPhoto = { id: string; url: string; alt_text: string | null };

export async function getProductImages(id: string): Promise<ProductPhoto[]> {
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) {
    throw new Error("Product not found");
  }
  return request<ProductPhoto[]>(`/api/v1/store/products/${id}/images`, true);
}
