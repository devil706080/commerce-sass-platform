const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const ts = require("typescript");

const source = readFileSync(join(__dirname, "../src/app/api/v1/prescriptions/route.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});
const key = crypto.randomUUID();

function submit(body, fetch, extra = {}) {
  const handlers = {};
  const tenant = { mediaTenantContext: async () => "media", customerIdentityContext: async () => "identity" };
  new Function("require", "exports", "fetch", "process", outputText)(
    () => tenant, handlers, fetch, { env: { MEDIA_API_INTERNAL_URL: "http://media" } },
  );
  return handlers.POST(new Request("http://store.example.test/api/v1/prescriptions", {
    method: "POST", body, duplex: "half",
    headers: { Authorization: "Bearer customer", "X-Review-Sample": "1", "Idempotency-Key": key, ...extra },
  }));
}

test("empty sample POST forwards no bytes and preserves the request key and both contexts", async () => {
  for (const body of [undefined, new Uint8Array(0)]) {
    const response = await submit(body, async (url, options) => {
      assert.equal(new URL(url).pathname, "/api/v1/customers/me/documents/submissions/sample");
      assert.equal(options.body, undefined);
      assert.equal(options.headers["Idempotency-Key"], key);
      assert.equal(options.headers["X-Tenant-Context"], "media");
      assert.equal(options.headers["X-Identity-Context"], "identity");
      return Response.json({ id: key }, { status: 201 });
    });
    assert.equal(response.status, 201);
  }
});

test("sample requests reject bytes, file types and invalid keys before forwarding", async () => {
  const blocked = () => assert.fail("unexpected upstream call");
  const stream = new ReadableStream({ start(c) {
    c.enqueue(new Uint8Array(0)); c.enqueue(new Uint8Array([1])); c.close();
  } });
  assert.equal((await submit(stream, blocked)).status, 400);
  assert.equal((await submit(undefined, blocked, { "Content-Type": "image/png" })).status, 400);
  assert.equal((await submit(undefined, blocked, { "Idempotency-Key": "" })).status, 400);
});
