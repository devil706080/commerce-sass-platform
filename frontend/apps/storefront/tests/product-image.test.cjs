const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const ts = require("typescript");

const source = readFileSync(join(__dirname, "../src/app/api/products/[id]/image/route.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});
const product = "dd9e8cf9-bd68-4ebe-9510-b01b76c953df";
const asset = "aa63a141-b87e-4c01-aaf2-f163c414a048";

const catalogue = {};
const lib = readFileSync(join(__dirname, "../src/lib/catalogue.ts"), "utf8");
new Function("require", "exports", ts.transpileModule(lib, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText)(() => ({ cache: fn => fn }), catalogue);

async function imageRequest({ getProductImages, fetch, query = "" }) {
  const exports = {};
  const modules = {
    "@/lib/catalogue": { ...catalogue, getProductImages },
    "@/lib/tenant": { mediaTenantContext: async () => "test-context" },
  };
  new Function("require", "exports", "fetch", "process", outputText)(
    (name) => modules[name], exports, fetch, { env: { MEDIA_API_INTERNAL_URL: "http://media" } },
  );
  return exports.GET(new Request("http://store.example" + query), { params: Promise.resolve({ id: product }) });
}

test("published internal reference streams WebP with private caching", async () => {
  const response = await imageRequest({
    getProductImages: async (id) => {
      assert.equal(id, product);
      return [{ url: `/api/v1/media/${asset}/content` }];
    },
    fetch: async (url, options) => {
      assert.equal(url, `http://media/api/v1/store/media/${asset}/content`);
      assert.equal(options.headers["X-Tenant-Context"], "test-context");
      assert.equal(options.redirect, "error");
      return new Response("image bytes", { headers: { "content-type": "image/webp" } });
    },
  });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "private, no-store");
  assert.equal(await response.text(), "image bytes");
});

test("unpublished products and untrusted references never reach Media", async () => {
  for (const getProductImages of [
    async () => { throw new Error("Product not found"); },
    async () => [{ url: `https://example.test/api/v1/media/${asset}/content` }],
  ]) {
    let called = false;
    const response = await imageRequest({ getProductImages, fetch: async () => { called = true; } });
    assert.equal(called, false);
    assert.equal(response.status, 404);
  }
});

test("unexpected media types are not delivered", async () => {
  const response = await imageRequest({
    getProductImages: async () => [{ url: `/api/v1/media/${asset}/content` }],
    fetch: async () => new Response("unexpected content", { headers: { "content-type": "text/html" } }),
  });
  assert.equal(response.status, 503);
  assert.equal(await response.text(), "");
});

test("only image links belonging to the published product can select media", async () => {
  const second = "1bbeaf07-ac61-47e1-b999-8e6066bd3160";
  const getProductImages = async () => [
    { id: product, url: `/api/v1/media/${second}/content` },
    { id: second, url: `/api/v1/media/${asset}/content` },
  ];
  const response = await imageRequest({ getProductImages, query: "?image=" + second,
    fetch: async url => {
      assert.equal(url, `http://media/api/v1/store/media/${asset}/content`);
      return new Response("bytes", { headers: { "content-type": "image/webp" } });
    },
  });
  assert.equal(response.status, 200);
  for (const [query, status] of [
    ["?image=" + asset, 404], ["?image=../file", 400],
    ["?image=" + second + "&image=" + product, 400], ["?tenant=other", 400],
  ]) {
    const denied = await imageRequest({ getProductImages, query,
      fetch: async () => assert.fail("Unexpected media fetch"),
    });
    assert.equal(denied.status, status);
  }
});
