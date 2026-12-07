import { NextRequest, NextResponse } from "next/server";
import { cartTenantContext, checkoutTenantContext } from "@/lib/tenant";
import { cartCookieName, expireGuestCart, resolveCustomerCart } from "@/lib/customer-cart";

const uuid = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

function reply(body: unknown, status: number) {
  return NextResponse.json(body, { status, headers: { "Cache-Control": "private, no-store" } });
}

export async function POST(request: NextRequest, { params }: { params: Promise<{ path?: string[] }> }) {
  if (process.env.STOREFRONT_CHECKOUT_ENABLED !== "true") return reply({ detail: "Checkout unavailable" }, 404);
  const forwarded = process.env.STOREFRONT_TRUST_PROXY_HEADERS === "true";
  const host = request.headers.get(forwarded ? "x-forwarded-host" : "host");
  const protocol = forwarded ? request.headers.get("x-forwarded-proto") : request.nextUrl.protocol.slice(0, -1);
  if (!host || request.headers.get("origin") !== `${protocol}://${host}`) return reply({ detail: "Invalid origin" }, 403);
  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Bearer ") || authorization.length > 8192) return reply({ detail: "Sign in to check out" }, 401);
  const { path = [] } = await params;
  const confirm = path.length === 2 && uuid.test(path[0]) && path[1] === "confirm";
  if (path.length && !confirm) return reply({ detail: "Checkout route unavailable" }, 404);
  const base = process.env.CHECKOUT_API_INTERNAL_URL;
  const cartBase = process.env.CART_API_INTERNAL_URL;
  if (!base || !cartBase) return reply({ detail: "Checkout is temporarily unavailable" }, 503);
  try {
    const send = (url: string, tenant: string, body?: unknown, key?: string) => fetch(url, {
      method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(20000),
      headers: { Authorization: authorization, "Content-Type": "application/json",
        "X-Tenant-Context": tenant, ...(key ? { "Idempotency-Key": key } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    const checkoutContext = await checkoutTenantContext();
    if (confirm) {
      const result = await send(`${base}/api/v1/checkouts/${path[0]}/confirm`, checkoutContext);
      return reply(result.ok ? await result.json() : { detail: "Checkout could not be confirmed. Retry this checkout." }, result.status);
    }
    const key = request.headers.get("idempotency-key");
    if (!key || !uuid.test(key)) return reply({ detail: "Invalid checkout request ID" }, 400);
    const length = Number(request.headers.get("content-length"));
    if (!length || length > 4096) return reply({ detail: "Invalid address size" }, 413);
    const address = await request.json().catch(() => null);
    if (!address || typeof address !== "object" || Array.isArray(address)) return reply({ detail: "Invalid address" }, 422);
    const resolved = await resolveCustomerCart(request, cartBase.replace(/\/$/, ""), await cartTenantContext(), authorization);
    if (!resolved.ok) return reply({ detail: "Your account cart could not be loaded" }, resolved.status);
    const customerCart = await resolved.json();
    if (!uuid.test(customerCart?.id ?? "")) throw new Error("Invalid customer cart response");
    if (!customerCart.lines?.length) {
      const response = reply({ detail: "Add products to your cart first" }, 409);
      if (request.cookies.has(cartCookieName)) expireGuestCart(response);
      return response;
    }
    const result = await send(`${base}/api/v1/checkouts`, checkoutContext, { address, cart_id: customerCart.id }, key);
    const response = reply(result.ok ? await result.json() : { detail: "Could not prepare checkout. Check your delivery address and cart." }, result.status);
    if (request.cookies.has(cartCookieName)) expireGuestCart(response);
    return response;
  } catch {
    return reply({ detail: "Checkout is temporarily unavailable" }, 503);
  }
}
