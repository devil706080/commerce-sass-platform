import { NextRequest, NextResponse } from "next/server";
import { customerIdentityContext } from "@/lib/tenant";

export async function POST(request: NextRequest) {
  const reply = (data: unknown, status: number) => NextResponse.json(data, {
    status, headers: { "Cache-Control": "private, no-store" },
  });
  if (request.headers.get("sec-fetch-site") !== "same-origin") return reply({}, 403);
  const size = Number(request.headers.get("content-length"));
  if (!size || size > 1024) return reply({}, 413);
  if (request.headers.get("content-type") !== "application/json") return reply({}, 415);
  const body = await request.json().catch(() => null);
  if (!body || typeof body.email !== "string") return reply({}, 400);
  const cookie = "sign-in-attempt";
  const previous = request.cookies.get(cookie)?.value;
  const browser = previous && /^[a-f0-9-]{36}$/.test(previous) ? previous : crypto.randomUUID();
  try {
    const url = new URL("/api/v1/customers/discovery", process.env.IDENTITY_API_INTERNAL_URL);
    const result = await fetch(url, {
      method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000),
      headers: { "Content-Type": "application/json", "X-Tenant-Context": await customerIdentityContext() },
      body: JSON.stringify({ email: body.email, browser }),
    });
    const response = reply(result.ok ? await result.json() : {}, result.status);
    if (browser !== previous) response.cookies.set(cookie, browser, {
      httpOnly: true, sameSite: "strict", secure: request.nextUrl.protocol === "https:",
      path: "/api/v1/customers/discovery", maxAge: 600,
    });
    return response;
  } catch { return reply({}, 503); }
}
