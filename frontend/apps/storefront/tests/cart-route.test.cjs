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
const customerCart = ts.transpileModule(readFileSync(join(__dirname, "../src/lib/customer-cart.ts"), "utf8"), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText;

function route(fetch) {
  const exports = {};
  const helper = {};
  new Function("exports", "fetch", customerCart)(helper, fetch);
  new Function("require", "exports", "fetch", "process", outputText)(
    (name) => name === "@/lib/tenant" ? { cartTenantContext: async () => "test-context" } : name === "@/lib/cart-summary" ? { withCartSummary: async cart => cart } : name === "@/lib/customer-cart" ? helper : require(name),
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

function addWithCookie() {
  const req = request("http://store.example.test", { product_id: id, quantity: 1 });
  req.cookies.set("store_cart", id + "." + guestToken);
  return req;
}

test("adding after checkout rotates the inactive guest cart and replays the same item once", async () => {
  const nextId = "156efdcd-dc48-4b0b-bceb-98030f1160d2";
  const nextToken = "b".repeat(43);
  const calls = [];
  const api = route(async (url, init) => {
    calls.push({ url, ...init });
    if (calls.length === 1) return Response.json({ detail: "Cart is not active" }, { status: 409 });
    if (calls.length === 2) return Response.json({ cart: { id: nextId }, guest_token: nextToken });
    return Response.json({ id: nextId, lines: [{ quantity: 1 }] });
  });
  const result = await api.POST(addWithCookie(), context);
  assert.equal(result.status, 200);
  assert.deepEqual(calls.map(c => c.url), [
    `http://cart/api/v1/carts/${id}/lines`, "http://cart/api/v1/carts", `http://cart/api/v1/carts/${nextId}/lines`,
  ]);
  assert.deepEqual(calls.map(c => c.headers["X-Guest-Cart-Token"]), [guestToken, undefined, nextToken]);
  assert.equal(calls[0].headers["Idempotency-Key"], calls[2].headers["Idempotency-Key"]);
  assert.equal(calls[0].body, calls[2].body);
  assert.match(result.headers.get("set-cookie"), new RegExp(nextId));
  assert.match(result.headers.get("set-cookie"), /Path=\/api\/v1\/cart; Max-Age=0/);
});

test("reading a merged cart leaves its checkout retry cookie intact", async () => {
  const api = route(async () => Response.json({ detail: "Cart is not active" }, { status: 409 }));
  const req = new NextRequest("http://store.example.test/api/v1/cart", {
    headers: { host: "store.example.test", cookie: `store_cart=${id}.${guestToken}` },
  });
  const result = await api.GET(req, { params: Promise.resolve({}) });
  assert.equal(result.status, 200);
  assert.deepEqual((await result.json()).lines, []);
  assert.equal(result.headers.get("set-cookie"), null);
});

test("signed-in cart keeps active and saved lines after the guest cookie is retired", async () => {
  const customer = { id: "156efdcd-dc48-4b0b-bceb-98030f1160d2", lines: [{ quantity: 2 }],
    saved_lines: [{ quantity: 1 }] };
  const api = route(async (url, init) => {
    assert.equal(init.headers.Authorization, "Bearer test-customer");
    if (url.endsWith("/merge")) {
      assert.deepEqual(JSON.parse(init.body), { guest_cart_id: id, guest_token: guestToken });
      return Response.json(customer);
    }
    assert.equal(url, "http://cart/api/v1/carts");
    return Response.json({ cart: customer, guest_token: null }, { status: 201 });
  });
  for (const cookie of [`store_cart=${id}.${guestToken}`, ""]) {
    const req = new NextRequest("http://store.example.test/api/v1/cart", {
      headers: { authorization: "Bearer test-customer", cookie },
    });
    const result = await api.GET(req, { params: Promise.resolve({}) });
    assert.equal(result.status, 200);
    assert.deepEqual(await result.json(), customer);
    if (cookie) assert.match(result.headers.get("set-cookie"), /Max-Age=0/);
  }
});

test("stock conflicts and authorization denials never replace the cart", async () => {
  for (const [status, detail] of [[409, "Only 1 units are currently available"], [403, "Cart access denied"]]) {
    let calls = 0;
    const api = route(async () => {
      calls++;
      return Response.json({ detail }, { status });
    });
    const result = await api.POST(addWithCookie(), context);
    assert.equal(result.status, status);
    assert.equal(result.headers.get("set-cookie"), null);
    assert.equal(calls, 1);
  }
});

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
