const assert = require("node:assert/strict");
const { test } = require("node:test");
const load = require("./load.cjs");

test("admin restricts notification routes and replaces forged identity headers", async t => {
  Object.assign(process.env, {
    NOTIFICATIONS_API_INTERNAL_URL: "http://notifications", IDENTITY_API_INTERNAL_URL: "http://identity",
    TENANT_CONTEXT_BROKER_TOKEN: "broker", CONTROL_PLANE_INTERNAL_URL: "http://control",
  });
  const { tenantProxy } = load("src/lib/server/tenant-proxy.ts");
  const request = new Request("https://admin.example.test/inbox", { headers: {
    host: "admin.example.test", authorization: "Bearer staff", "X-Identity-Context": "forged",
  }});
  request.nextUrl = new URL(request.url);
  const visit = path => tenantProxy(request, { params: Promise.resolve({ service: "notifications", path: path.split("/") }) });
  const transport = t.mock.method(global, "fetch", async (url, options) => {
    const target = new URL(url);
    if (target.hostname === "control") return Response.json({ token: target.searchParams.get("service_key") });
    assert.equal(target.pathname, "/api/v1/inbox/tenant_admin/unread");
    assert.equal(options.headers.get("X-Identity-Context"), "identity_access");
    assert.equal(options.headers.get("X-Tenant-Context"), "notifications");
    return Response.json({ unread: 0 });
  });
  assert.equal((await visit("_internal/v1/events")).status, 404);
  assert.equal((await visit("api/v1/inbox/storefront")).status, 404);
  assert.equal(transport.mock.callCount(), 0);
  assert.equal((await visit("api/v1/inbox/tenant_admin/unread")).status, 200);
});
