import { NextRequest, NextResponse } from "next/server";
import { customerIdentityContext } from "@/lib/tenant";

export async function requireCustomer(request: NextRequest, register = false) {
  const authorization = request.headers.get("authorization");
  const headers = { "Cache-Control": "private, no-store" };
  if (!authorization?.startsWith("Bearer ") || authorization.length > 8192) {
    return NextResponse.json({ detail: "Sign in required" }, { status: 401, headers });
  }
  try {
    const base = process.env.IDENTITY_API_INTERNAL_URL;
    if (!base) throw new Error("Identity unavailable");
    const response = await fetch(`${base}/api/v1/customers/me`, {
      method: register ? "POST" : "GET",
      headers: { Authorization: authorization, "X-Tenant-Context": await customerIdentityContext() },
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
    });
    if (response.ok) {
      const { tenant_id, subject } = await response.json();
      if (!tenant_id || !subject) throw new Error("Missing membership");
      return { customer: JSON.stringify([tenant_id, subject]) };
    }
    if (response.status === 403 || response.status === 401) {
      return NextResponse.json({ detail: "This account is not registered with this store" }, {
        status: response.status, headers,
      });
    }
    throw new Error("Identity unavailable");
  } catch {
    return NextResponse.json({ detail: "Customer access is temporarily unavailable" }, { status: 503, headers });
  }
}
