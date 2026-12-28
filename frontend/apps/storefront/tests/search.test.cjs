const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { randomUUID } = require("node:crypto");
const ts = require("typescript");

const source = readFileSync(join(__dirname, "../src/lib/search.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});

function search(fetch, catalogue = {}) {
  const exports = {};
  const modules = {
    "server-only": {},
    "./catalogue": catalogue,
    "./tenant": { searchTenantContext: async () => "search", catalogueTenantContext: async () => "catalogue" },
  };
  new Function("require", "exports", "fetch", "process", outputText)(
    name => modules[name], exports, fetch, { env: { SEARCH_API_INTERNAL_URL: "http://search" } },
  );
  return exports.discover;
}

test("ranked pages preserve order and exclude stale and unpublished products", async () => {
  const ids = Array.from({ length: 4 }, () => randomUUID());
  const cursor = "12:200:" + ids[3];
  const discover = search(async (url, options) => {
    assert.equal(options.headers["X-Tenant-Context"], "search");
    assert.equal(url.searchParams.get("category"), "care");
    assert.equal(url.searchParams.get("cursor"), cursor);
    return Response.json({ items: ids.map(product_id => ({ product_id })), next_cursor: null });
  }, {
    async getProduct(id, context) {
      assert.equal(context, "catalogue");
      if (id === ids[1]) throw new Error("Product not found");
      return { id, published: id !== ids[2] };
    },
  });
  const page = await discover({ q: "sample", category: "care", cursor });
  assert.deepEqual(page.products.map(p => p.id), [ids[0], ids[3]]);
});

test("outage falls back to bounded catalogue pages without dropping category", async () => {
  const discover = search(async () => new Response(null, { status: 503 }), {
    async listProducts(q, limit, category, offset) {
      assert.deepEqual([q, limit, category, offset], ["sample", 9, "care", 0]);
      return Array.from({ length: 9 }, () => ({ id: randomUUID() }));
    },
  });
  const page = await discover({ q: "sample", category: "care" });
  assert.equal(page.products.length, 8);
  assert.equal(page.next, "offset-8");
  assert.match(page.notice, /Basic search/);
  const filtered = await discover({ q: "sample", manufacturer: "Maker" });
  assert.deepEqual(filtered.products, []);
  assert.match(filtered.notice, /unavailable/);
});

test("stale cursors and invalid terms do not silently broaden the search", async () => {
  let calls = 0;
  const discover = search(async () => {
    calls++;
    return new Response(null, { status: 409 });
  });
  for (const q of ["!", "a", "word ".repeat(13)]) {
    assert.deepEqual((await discover({ q })).products, []);
  }
  assert.match((await discover({ q: "sample", cursor: "1:2:" + randomUUID() })).notice, /changed/);
  assert.equal(calls, 1);
});
