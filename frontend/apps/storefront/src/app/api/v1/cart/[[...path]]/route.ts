import { NextRequest, NextResponse } from "next/server";
import { cartTenantContext } from "@/lib/tenant";

import { withCartSummary } from "@/lib/cart-summary";
import { cartCookieName as cookieName, cartIdPattern as uuid, guestTokenPattern as guestToken,
  expireGuestCart, resolveCustomerCart } from "@/lib/customer-cart";

const noStore = { "Cache-Control": "private, no-store" };

function reply(body: unknown, status = 200) {
  return NextResponse.json(body, { status, headers: noStore });
}

async function readLine(request: Request): Promise<unknown> {
  const reader = request.body?.getReader();
  if (!reader) return null;
  const decoder = new TextDecoder();
  let bytes = 0;
  let json = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return JSON.parse(json + decoder.decode());
      bytes += value.byteLength;
      if (bytes > 2048) {
        await reader.cancel();
        return null;
      }
      json += decoder.decode(value, { stream: true });
    }
  } catch {
    return null;
  } finally {
    reader.releaseLock();
  }
}

async function cart(request: NextRequest, { params }: { params: Promise<{ path?: string[] }> }) {
  if (process.env.STOREFRONT_CART_ENABLED !== "true") return reply({ detail: "Cart unavailable" }, 404);
  const { path = [] } = await params;
  const method = request.method;
  const read = method === "GET" && path.length === 0;
  const add = method === "POST" && path.length === 1 && path[0] === "lines";
  const line = ["PATCH", "DELETE"].includes(method) && path.length === 2
    && path[0] === "lines" && uuid.test(path[1]);
  if (!read && !add && !line) return reply({ detail: "Cart route not found" }, 404);

  const forwarded = process.env.STOREFRONT_TRUST_PROXY_HEADERS === "true";
  const host = forwarded ? request.headers.get("x-forwarded-host") : request.headers.get("host");
  const protocol = forwarded ? request.headers.get("x-forwarded-proto") : request.nextUrl.protocol.slice(0, -1);
  const origin = host && `${protocol}://${host}`;
  if (!read && (!origin || request.headers.get("origin") !== origin)) {
    return reply({ detail: "Invalid request origin" }, 403);
  }

  const [savedId, savedToken] = request.cookies.get(cookieName)?.value.split(".") ?? [];
  const authorization = request.headers.get("authorization");
  if (authorization && (!authorization.startsWith("Bearer ") || authorization.length > 8192)) {
    return reply({ detail: "Invalid customer authorization" }, 401);
  }
  let id = uuid.test(savedId ?? "") && guestToken.test(savedToken ?? "") ? savedId : "";
  let token = id ? savedToken : "";
  if (!authorization && !id && read) return reply({ lines: [], estimated_subtotal_cents: 0 });
  if (!authorization && !id && !add) return reply({ detail: "Cart not found" }, 404);

  const base = process.env.CART_API_INTERNAL_URL?.replace(/\/$/, "");
  if (!base) return reply({ detail: "Cart is temporarily unavailable" }, 503);
  try {
    const context = await cartTenantContext();
    const send = (suffix: string, init: RequestInit) => fetch(`${base}/api/v1/carts${suffix}`, {
      ...init, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(7000),
      headers: { "X-Tenant-Context": context, "Content-Type": "application/json",
        ...(authorization && { Authorization: authorization }),
        ...(suffix && token && { "X-Guest-Cart-Token": token }), ...init.headers },
    });
    let body: string | undefined;
    let key: string | null = null;
    if (add || method === "PATCH") {
      key = request.headers.get("idempotency-key");
      if (!key || !uuid.test(key)) return reply({ detail: "Invalid request ID" }, 400);
      const input = await readLine(request) as { product_id?: string; quantity?: number; saved_for_later?: boolean } | null;
      if (method === "PATCH" && input && typeof input.saved_for_later === "boolean" && input.quantity === undefined) {
        body = JSON.stringify({ saved_for_later: input.saved_for_later });
      } else {
        if (!input || (input.saved_for_later !== undefined && !(add && input.saved_for_later === true)) || typeof input.quantity !== "number" || !Number.isInteger(input.quantity)
          || input.quantity < 1 || input.quantity > 1000 || (add && !uuid.test(input.product_id ?? ""))) {
          return reply({ detail: "Invalid cart item or quantity" }, 422);
        }
        body = JSON.stringify(add ? { product_id: input.product_id, quantity: input.quantity, saved_for_later: input.saved_for_later } : { quantity: input.quantity });
      }
    }
    if (authorization) {
      const resolved = await resolveCustomerCart(request, base, context, authorization);
      const cart = await resolved.json().catch(() => null);
      if (!resolved.ok) return reply({ detail: typeof cart?.detail === "string" && resolved.status < 500
        ? cart.detail : "Could not load your account cart" }, resolved.status < 500 ? resolved.status : 503);
      if (!uuid.test(cart?.id ?? "")) throw new Error("Invalid customer cart response");
      id = cart.id;
      token = "";
      const response = read ? resolved : await send(`/${id}/lines${line ? `/${path[1]}` : ""}`, {
        method, body, headers: key ? { "Idempotency-Key": key } : undefined,
      });
      const data = read ? cart : await response.json().catch(() => null);
      const result = response.ok ? reply(await withCartSummary(data))
        : reply({ detail: response.status === 409 && typeof data?.detail === "string"
          ? data.detail : "Cart request could not be completed" }, response.status < 500 ? response.status : 503);
      if (savedId) expireGuestCart(result);
      return result;
    }
    let created = false;
    async function createGuestCart() {
      const response = await send("", { method: "POST" });
      if (!response.ok) throw new Error("Guest cart unavailable");
      const result = await response.json();
      id = result.cart?.id;
      token = result.guest_token;
      if (!uuid.test(id ?? "") || !guestToken.test(token ?? "")) throw new Error("Invalid cart response");
      created = true;
    }
    if (!id) await createGuestCart();
    const suffix = read ? "" : add ? "/lines" : `/lines/${path[1]}`;
    const dispatch = () => send(`/${id}${suffix}`, {
      method, body, headers: key ? { "Idempotency-Key": key } : undefined,
    });
    let response = await dispatch();
    let data = await response.json().catch(() => null);
    if (response.status === 409 && data?.detail === "Cart is not active") {
      // A checkout retry may still need the merged guest handle. Rotate it only on a new add.
      if (read) return reply({ lines: [], estimated_subtotal_cents: 0 });
      if (add && !created) {
        await createGuestCart();
        response = await dispatch();
        data = await response.json().catch(() => null);
      }
    }
    const downstreamMissing = read && [403, 404].includes(response.status);
    const result = downstreamMissing ? reply({ lines: [], estimated_subtotal_cents: 0 })
      : response.ok ? reply(await withCartSummary(data))
      : response.status === 409 && typeof data?.detail === "string" ? reply({ detail: data.detail }, 409)
      : reply({ detail: "Cart request could not be completed" }, response.status < 500 ? response.status : 503);
    if (downstreamMissing) {
      result.cookies.set(cookieName, "", { path: "/api/v1", maxAge: 0 });
      result.headers.append("Set-Cookie", `${cookieName}=; Path=/api/v1/cart; Max-Age=0; HttpOnly; SameSite=Lax`);
    }
    if (created || response.ok) {
      result.cookies.set(cookieName, `${id}.${token}`, {
        httpOnly: true, sameSite: "lax", secure: protocol === "https", path: "/api/v1",
        maxAge: 60 * 60 * 24 * 14,
      });
      // Expire the older, more specific path so it cannot shadow the replacement.
      result.headers.append("Set-Cookie", `${cookieName}=; Path=/api/v1/cart; Max-Age=0; HttpOnly; SameSite=Lax`);
    }
    return result;
  } catch {
    return reply({ detail: "Cart is temporarily unavailable" }, 503);
  }
}

export const GET = cart;
export const POST = cart;
export const PATCH = cart;
export const DELETE = cart;
