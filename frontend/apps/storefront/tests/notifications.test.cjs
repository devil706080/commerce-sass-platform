const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const ts = require("typescript");

test("storefront only forwards authorized inbox actions and signed contexts", async () => {
  const source = readFileSync(join(__dirname, "../src/app/api/v1/notifications/[[...path]]/route.ts"), "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  });
  const handlers = {};
  const identity = { notificationsTenantContext: async () => "tenant", customerIdentityContext: async () => "identity" };
  const transport = async (url, options) => {
    assert.equal(url.pathname, "/api/v1/inbox/storefront/read");
    assert.equal(url.search, "?event_id=example");
    assert.equal(options.headers["X-Identity-Context"], "identity");
    assert.equal(options.headers["X-Tenant-Context"], "tenant");
    return Response.json({ unread: 0 });
  };
  new Function("require", "exports", "fetch", "process", outputText)(
    name => name === "next/server" ? { NextResponse: Response } : identity, handlers, transport,
    { env: { NOTIFICATIONS_API_INTERNAL_URL: "http://notifications" } },
  );
  const request = new Request("http://store.test", { method: "POST" });
  request.nextUrl = new URL("http://store.test/?recipient_id=foreign&event_id=example");
  const visit = path => handlers.POST(request, { params: Promise.resolve({ path: [path] }) });
  assert.equal((await visit("read")).status, 401);
  request.headers.set("Authorization", "Bearer customer");
  assert.equal((await visit("tenant_admin")).status, 404);
  assert.equal((await visit("read")).status, 200);
});
