const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { NextRequest } = require("next/server");
const ts = require("typescript");

const id = "79ce6249-5220-42d1-ab9c-0efc506cddd0";
const guestToken = "a".repeat(43);
const url = "http://store.example.test/api/v1/cart/lines";
const source = readFileSync(join(__dirname, "../src/app/api/v1/cart/[[...path]]/route.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});

function route(fetch) {
  const exports = {};
  new Function("require", "exports", "fetch", "process", outputText)(
    (name) => name === "@/lib/tenant" ? { cartTenantContext: async () => "test-context" } : name === "@/lib/cart-summary" ? { withCartSummary: async cart => cart } : require(name),
    exports, fetch, { env: { STOREFRONT_CART_ENABLED: "true", CART_API_INTERNAL_URL: "http://cart" } },
  );
  return exports;
}

function request(origin, body) {
  return new NextRequest(url, {
    method: "POST", body: JSON.stringify(body),
    headers: { origin, host: "store.example.test", "idempotency-key": id },
  });
}
const context = { params: Promise.resolve({ path: ["lines"] }) };

test("guest cart cookie is HttpOnly and browser values cannot set the price", async () => {
  const visited = [];
  const api = route(async (target, init) => {
    visited.push(target);
    if (visited.length === 1) return Response.json({ cart: { id }, guest_token: guestToken });
    assert.equal(init.headers["X-Guest-Cart-Token"], guestToken);
    assert.equal(init.headers["Idempotency-Key"], id);
    assert.deepEqual(JSON.parse(init.body), { product_id: id, quantity: 2 });
    return Response.json({ lines: [] });
  });
  const response = await api.POST(request("http://store.example.test", {
    product_id: id, quantity: 2, estimated_unit_price_cents: 1,
  }), context);
  assert.equal(response.status, 200);
  assert.match(response.headers.get("set-cookie"), /HttpOnly/i);
  assert.deepEqual(await response.json(), { lines: [] });
  assert.deepEqual(visited, ["http://cart/api/v1/carts", `http://cart/api/v1/carts/${id}/lines`]);
});

test("cross-origin writes and oversized input are rejected before calling Cart", async () => {
  const api = route(() => assert.fail("Cart should not have been called"));
  assert.equal((await api.POST(request("http://other.example.test", {}), context)).status, 403);
  assert.equal((await api.POST(request("http://store.example.test", {
    product_id: id, quantity: 2, filler: "x".repeat(3000),
  }), context)).status, 422);
});
