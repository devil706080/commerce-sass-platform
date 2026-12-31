import { NextRequest, NextResponse } from "next/server";
import { customerIdentityContext, notificationsTenantContext } from "@/lib/tenant";

type Context = { params: Promise<{ path?: string[] }> };

async function proxy(request: NextRequest, context: Context) {
  const reply = (data: unknown, status: number) => NextResponse.json(data, {
    status, headers: { "Cache-Control": "private, no-store" },
  });
  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Bearer ")) return reply({}, 401);
  const path = (await context.params).path?.join("/") ?? "";
  const allowed = request.method === "GET" ? ["", "unread"] : ["read", "read-all"];
  if (!allowed.includes(path)) return reply({}, 404);
  try {
    const url = new URL("/api/v1/inbox/storefront" + (path ? "/" + path : ""), process.env.NOTIFICATIONS_API_INTERNAL_URL);
    for (const key of ["cursor", "limit", "event_id"]) {
      const value = request.nextUrl.searchParams.get(key);
      if (value) url.searchParams.set(key, value);
    }
    const [tenant, identity] = await Promise.all([notificationsTenantContext(), customerIdentityContext()]);
    const response = await fetch(url, {
      method: request.method, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(7000),
      headers: { authorization, "X-Tenant-Context": tenant, "X-Identity-Context": identity },
    });
    return reply(response.ok ? await response.json() : {}, response.status);
  } catch { return reply({}, 503); }
}

export { proxy as GET, proxy as POST };
