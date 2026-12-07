import type { NextRequest, NextResponse } from "next/server";

export const cartCookieName = "store_cart";
export const cartIdPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export const guestTokenPattern = /^[A-Za-z0-9_-]{43}$/;

export async function resolveCustomerCart(request: NextRequest, base: string, context: string, authorization: string) {
  const [id, token] = request.cookies.get(cartCookieName)?.value.split(".") ?? [];
  const hasGuestCart = cartIdPattern.test(id ?? "") && guestTokenPattern.test(token ?? "");
  const headers = { Authorization: authorization, "X-Tenant-Context": context, "Content-Type": "application/json" };
  const send = (path: string, body?: object) => fetch(`${base}/api/v1/carts${path}`, {
    method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(20000),
    headers, ...(body && { body: JSON.stringify(body) }),
  });
  if (hasGuestCart) {
    const merged = await send("/merge", { guest_cart_id: id, guest_token: token });
    if (merged.status !== 404) return merged;
  }
  const result = await send("");
  return result.ok ? Response.json((await result.json()).cart) : result;
}

export function expireGuestCart(response: NextResponse) {
  response.cookies.set(cartCookieName, "", { path: "/api/v1", maxAge: 0 });
  response.headers.append("Set-Cookie", `${cartCookieName}=; Path=/api/v1/cart; Max-Age=0; HttpOnly; SameSite=Lax`);
}
