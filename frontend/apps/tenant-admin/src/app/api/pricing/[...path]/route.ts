import { NextRequest } from "next/server";
import { tenantProxy } from "@/lib/server/tenant-proxy";

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const resource = path.join("/");
  const permitted = (request.method === "GET" && resource === "prices")
    || (request.method === "PUT" && resource === "base-prices")
    || (request.method === "PUT" && /^offers\/[0-9a-f-]{36}$/i.test(resource))
    || (request.method === "POST" && resource === "offers")
    || (request.method === "POST" && /^offers\/[0-9a-f-]{36}\/stop$/i.test(resource));
  if (!permitted) return Response.json({ detail: "Pricing route not found" }, { status: 404 });
  return tenantProxy(request, { params: Promise.resolve({ service: "pricing", path: ["api", "v1", ...path] }) });
}

export const GET = proxy;
export const PUT = proxy;
export const POST = proxy;
