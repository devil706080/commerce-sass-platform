import "server-only";

import { cache } from "react";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import type { TenantBrand } from "./types";

type PublicStorefrontContext = {
  hostname: string;
  display_name: string;
  fallback_initials: string;
  theme_key: string;
  palette: {
    primary: string;
    primary_dark: string;
    accent: string;
    surface: string;
  };
  logo_media_id: string | null;
};

type TenantContextResponse = {
  token: string;
  expires_in: number;
};

const HOSTNAME = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const HEX_COLOR = /^#[0-9a-f]{6}$/i;

function parsePublicContext(value: unknown): PublicStorefrontContext {
  if (!value || typeof value !== "object") throw new Error("Invalid storefront context");
  const context = value as Partial<PublicStorefrontContext>;
  const palette = context.palette;
  if (
    typeof context.hostname !== "string" ||
    typeof context.display_name !== "string" ||
    typeof context.fallback_initials !== "string" ||
    typeof context.theme_key !== "string" ||
    !palette ||
    !HEX_COLOR.test(palette.primary ?? "") ||
    !HEX_COLOR.test(palette.primary_dark ?? "") ||
    !HEX_COLOR.test(palette.accent ?? "") ||
    !HEX_COLOR.test(palette.surface ?? "") ||
    (context.logo_media_id !== null && typeof context.logo_media_id !== "string")
  ) {
    throw new Error("Invalid storefront context");
  }
  return context as PublicStorefrontContext;
}

function internalUrl(name: "CONTROL_PLANE_INTERNAL_URL"): string {
  const value = process.env[name]?.replace(/\/$/, "");
  if (!value) throw new Error("Storefront tenant resolution is not configured");
  return value;
}

async function fetchWithTimeout(url: string, init: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    return await fetch(url, { ...init, signal: controller.signal, cache: "no-store" });
  } finally {
    clearTimeout(timeout);
  }
}

export const resolveStorefrontHostname = cache(async (): Promise<string> => {
  const headerStore = await headers();
  const trustProxy = process.env.STOREFRONT_TRUST_PROXY_HEADERS === "true";
  const source = trustProxy
    ? headerStore.get("x-forwarded-host") ?? headerStore.get("host")
    : headerStore.get("host");
  const authority = (source ?? "").split(",", 1)[0].trim().toLowerCase();
  const hostname = authority.split(":", 1)[0].replace(/\.$/, "");
  if (!HOSTNAME.test(hostname)) throw new Error("Invalid storefront hostname");
  return hostname;
});

const resolvePublicContext = cache(async (): Promise<PublicStorefrontContext> => {
  const hostname = await resolveStorefrontHostname();
  let response: Response;
  try {
    response = await fetchWithTimeout(
      `${internalUrl("CONTROL_PLANE_INTERNAL_URL")}/_public/storefront-context`,
      { headers: { Accept: "application/json", "X-Forwarded-Host": hostname } },
    );
  } catch {
    throw new Error("Tenant resolution is temporarily unavailable");
  }
  if (response.status === 404) notFound();
  if (!response.ok) throw new Error("Tenant resolution is temporarily unavailable");
  const context = parsePublicContext(await response.json());
  if (context.hostname !== hostname) throw new Error("Tenant domain resolution failed");
  return context;
});

export const resolveTenantBrand = cache(async (): Promise<TenantBrand> => {
  const context = await resolvePublicContext();
  return {
    name: context.display_name,
    shortName: context.fallback_initials,
    hostname: context.hostname,
    themeKey: context.theme_key,
    logoMediaId: context.logo_media_id,
    primary: context.palette.primary,
    primaryDark: context.palette.primary_dark,
    accent: context.palette.accent,
    surface: context.palette.surface,
  };
});

type StorefrontService = "notifications" | "search" | "inventory_fixture" | "catalogue_fixture" | "pricing" | "media_fixture" | "cart" | "checkout" | "identity_access";

const tenantContext = cache(async (serviceKey: StorefrontService): Promise<string> => {
  const hostname = await resolveStorefrontHostname();
  const brokerToken = process.env.TENANT_CONTEXT_BROKER_TOKEN;
  if (!brokerToken) throw new Error("Storefront service routing is not configured");
  const query = new URLSearchParams({
    service_key: serviceKey,
    channel: "storefront",
  });
  let response: Response;
  try {
    response = await fetchWithTimeout(
      `${internalUrl("CONTROL_PLANE_INTERNAL_URL")}/_internal/tenant-context?${query}`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          Authorization: `Bearer ${brokerToken}`,
          "X-Forwarded-Host": hostname,
        },
      },
    );
  } catch {
    throw new Error("Storefront service routing is temporarily unavailable");
  }
  if (response.status === 404) notFound();
  if (!response.ok) throw new Error("Storefront service routing is temporarily unavailable");
  const context = (await response.json()) as Partial<TenantContextResponse>;
  if (
    typeof context.token !== "string" ||
    !context.token ||
    typeof context.expires_in !== "number" ||
    context.expires_in <= 0
  ) {
    throw new Error("Storefront service routing returned an invalid context");
  }
  return context.token;
});

export const catalogueTenantContext = cache(
  async (): Promise<string> => tenantContext("catalogue_fixture"),
);

export const pricingTenantContext = cache(
  async (): Promise<string> => tenantContext("pricing"),
);

export function searchTenantContext(): Promise<string> {
  return tenantContext("search");
}

export function mediaTenantContext(): Promise<string> {
  return tenantContext("media_fixture");
}

export function inventoryTenantContext(): Promise<string> {
  return tenantContext("inventory_fixture");
}

export function checkoutTenantContext(): Promise<string> {
  return tenantContext("checkout");
}

export function cartTenantContext(): Promise<string> {
  return tenantContext("cart");
}

export function brandStyle(brand: TenantBrand): React.CSSProperties {
  return {
    "--brand": brand.primary,
    "--brand-dark": brand.primaryDark,
    "--accent": brand.accent,
    "--surface": brand.surface,
  } as React.CSSProperties;
}

export function customerIdentityContext(): Promise<string> {
  return tenantContext("identity_access");
}

export function notificationsTenantContext(): Promise<string> {
  return tenantContext("notifications");
}
