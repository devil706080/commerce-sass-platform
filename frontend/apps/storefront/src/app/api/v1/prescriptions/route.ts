import { customerIdentityContext, mediaTenantContext } from "@/lib/tenant";

const headers = { "Cache-Control": "private, no-store" };

async function hasContent(body: Request["body"]) {
  if (!body) return false;
  const reader = body.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return false;
      if (value.byteLength) {
        void reader.cancel().catch(() => {});
        return true;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

async function forward(request: Request) {
  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Bearer ") || authorization.length > 8192) {
    return new Response(null, { status: 401, headers });
  }
  const upload = request.method === "POST";
  const page = new URL(request.url).searchParams.get("page") || "1";
  const type = request.headers.get("content-type") || "";
  const key = request.headers.get("idempotency-key") || "";
  const sample = upload && request.headers.get("x-review-sample") === "1";
  if (upload && !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(key)) {
    return new Response(null, { status: 400, headers });
  }
  try {
    // Next.js can expose a readable stream even for a zero-byte POST.
    if (sample && (type || await hasContent(request.body))) {
      return new Response(null, { status: 400, headers });
    }
    if (upload && !sample && (!request.body || !["image/jpeg", "image/png", "image/webp"].includes(type))) {
      return new Response(null, { status: 400, headers });
    }
    const base = process.env.MEDIA_API_INTERNAL_URL;
    if (!base) throw Error();
    const [media, identity] = await Promise.all([mediaTenantContext(), customerIdentityContext()]);
    const options: RequestInit & { duplex?: "half" } = {
      method: request.method, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(30000),
      headers: {
        Authorization: authorization, "X-Tenant-Context": media, "X-Identity-Context": identity,
        ...(upload ? { "Idempotency-Key": key } : {}),
        ...(upload && !sample ? { "Content-Type": type } : {}),
      },
      ...(upload && !sample ? { body: request.body, duplex: "half" as const } : {}),
    };
    const response = await fetch(
      `${base}/api/v1/customers/me/documents/submissions${sample ? "/sample" : ""}?page=${encodeURIComponent(page)}`, options,
    );
    return new Response(response.ok ? response.body : null, {
      status: response.status, headers: { ...headers, "Content-Type": "application/json" },
    });
  } catch {
    return new Response(null, { status: 503, headers });
  }
}

export const GET = forward;
export const POST = forward;
