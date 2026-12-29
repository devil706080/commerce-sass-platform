import { NextRequest, NextResponse } from "next/server";
import { customerIdentityContext } from "@/lib/tenant";

const headers = { "Cache-Control": "private, no-store" };

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const path = (await context.params).path.join("/");
  const method = request.method;
  const allowed = path === "profile" ? ["GET", "PUT"] : path === "addresses" ? ["POST"]
    : /^addresses\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(path) ? ["PUT", "DELETE"] : [];
  const fail = (status: number) => NextResponse.json({ detail: "Account request failed" }, { status, headers });
  if (!allowed.includes(method)) return fail(404);
  const auth = request.headers.get("authorization");
  if (!auth?.startsWith("Bearer ") || auth.length > 8192) return fail(401);
  const base = process.env.IDENTITY_API_INTERNAL_URL;
  if (!base) return fail(503);
  try {
    let body;
    if (method === "PUT" || method === "POST") {
      if (request.headers.get("content-type")?.split(";")[0] !== "application/json") return fail(415);
      const length = Number(request.headers.get("content-length"));
      if (!length || length > 8192) return fail(413);
      body = await request.text();
    }
    const result = await fetch(`${base}/api/v1/customers/me/${path}`, {
      method, body, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
      headers: { Authorization: auth, "Content-Type": "application/json", "X-Tenant-Context": await customerIdentityContext() },
    });
    if (!result.ok) return fail(result.status >= 500 ? 503 : result.status);
    return NextResponse.json(await result.json(), { status: result.status, headers });
  } catch { return fail(503); }
}

export { proxy as GET, proxy as PUT, proxy as POST, proxy as DELETE };
