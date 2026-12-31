import { NextRequest, NextResponse } from "next/server";
import { checkoutTenantContext } from "@/lib/tenant";

export async function GET(request: NextRequest) {
  const reply = (data: unknown, status: number) => NextResponse.json(data, {
    status, headers: { "Cache-Control": "private, no-store" },
  });
  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Bearer ")) return reply({ detail: "Sign in required" }, 401);
  try {
    const events = request.nextUrl.searchParams.getAll("event_id");
    if (events.length > 10) return reply({}, 400);
    const path = events.length ? "/api/v1/customer-orders/notification-products" : "/api/v1/customer-orders";
    const url = new URL(path, process.env.CHECKOUT_API_INTERNAL_URL);
    for (const event of events) url.searchParams.append("event_id", event);
    for (const key of ["order_id", "cursor", "q", "days", "unshipped"]) {
      const value = request.nextUrl.searchParams.get(key);
      if (value) url.searchParams.set(key, value);
    }
    const response = await fetch(url, { cache: "no-store", redirect: "error",
      signal: AbortSignal.timeout(12000), headers: { authorization, "X-Tenant-Context": await checkoutTenantContext() } });
    return reply(response.ok ? await response.json() : { detail: "Orders unavailable" }, response.status);
  } catch { return reply({ detail: "Orders temporarily unavailable" }, 503); }
}

export async function POST(request: NextRequest) {
  const auth = request.headers.get("authorization");
  if (!auth?.startsWith("Bearer ")) return NextResponse.json({}, {status:401});
  const id = request.nextUrl.searchParams.get("order_id") || "";
  if (!/^[a-f0-9-]{36}$/i.test(id)) return NextResponse.json({}, {status:400});
  const size = Number(request.headers.get("content-length"));
  if (!size || size > 8192) return NextResponse.json({}, {status:413});
  try {
    const action = request.nextUrl.searchParams.get("action") === "cancel" ? "cancel" : "requests";
    const url = new URL(`/api/v1/customer-orders/${id}/${action}`, process.env.CHECKOUT_API_INTERNAL_URL);
    const result = await fetch(url, {method:"POST", cache:"no-store", redirect:"error",
      signal:AbortSignal.timeout(12000), headers:{Authorization:auth, "Content-Type":"application/json",
      "X-Tenant-Context":await checkoutTenantContext()},body:JSON.stringify(await request.json())});
    return NextResponse.json(await result.json(), {status:result.status});
  } catch { return NextResponse.json({}, {status:503}); }
}
