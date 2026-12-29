const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const ts = require("typescript");

function load(path, imports, fetch, endpoint = "https://postal.example/pincode") {
  const source = readFileSync(join(__dirname, "../src", path), "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  });
  const exports = {};
  new Function("require", "exports", "fetch", "process", compiled.outputText)(
    name => imports[name] ?? require(name), exports, fetch, { env: { INDIA_POSTAL_API_URL: endpoint, INDIA_POSTAL_FALLBACK_URL: "https://fallback.example/api/" } },
  );
  return exports;
}

const office = { Pincode: "123456", Country: "India", State: "State", Name: "Village", Block: "Town" };
const result = offices => Response.json([{ Status: "Success", PostOffice: offices }]);

function lookup(fetch, access = { customer: "test" }, endpoint) {
  const postal = load("lib/postal.ts", {}, fetch, endpoint);
  const route = load("app/api/v1/locations/IN/pincodes/[pin]/route.ts", {
    "@/lib/postal": postal, "@/lib/require-customer": { requireCustomer: async () => access },
  });
  return (pin = office.Pincode) => route.GET({}, { params: Promise.resolve({ pin }) });
}

test("only the PIN leaves the server and only matching Indian locations return", async () => {
  let calls = 0;
  const get = lookup(async (url, options) => {
    calls++;
    assert.equal(url.href, "https://postal.example/pincode/123456");
    assert.deepEqual(options.headers, { Accept: "application/json" });
    assert.equal(options.redirect, "error");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "omit");
    return result([office, { ...office, Country: "Other" }, { ...office, Pincode: "999999" }]);
  });
  const response = await get();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("cache-control"), /no-store/);
  assert.deepEqual(await response.json(), { locations: [{ locality: "Village", city: "Town", region: "State" }] });
  await get();
  assert.equal(calls, 2);
});

test("invalid PIN, unregistered customer and insecure configuration never contact the provider", async () => {
  let calls = 0;
  const send = async () => { calls++; return result([office]); };
  for (const pin of ["000000", "12345", "1234567", "../123", "12345a"]) {
    assert.equal((await lookup(send)(pin)).status, 400);
  }
  assert.equal((await lookup(send, new Response(null, { status: 403 }))()).status, 403);
  assert.equal((await lookup(send, undefined, "http://postal.example/")()).status, 503);
  assert.equal(calls, 0);
});

test("missing, malformed, oversized or slow data fails safely", async () => {
  assert.equal((await lookup(async url => url.host === "fallback.example" ? Response.json({ features: [] }) : result([]))()).status, 404);
  for (const send of [async () => Response.json({}), async () => Response.json("x".repeat(132000)),
    async () => { throw new Error("timeout"); }]) {
    assert.equal((await lookup(send)()).status, 503);
  }
});

test("outbound request budget is enforced", async () => {
  const get = lookup(async () => result([office]));
  for (let count = 0; count < 30; count++) assert.equal((await get()).status, 200);
  assert.equal((await get()).status, 429);
});

test("fallback accepts only exact Indian PIN results with one unambiguous city", async () => {
  const place = { countrycode: "IN", postcode: office.Pincode, city: "Town", state: "State" };
  const features = [{ properties: { ...place, countrycode: "ZA" } },
    { properties: { ...place, postcode: "123457" } }];
  const get = lookup(async url => {
    if (url.host === "postal.example") {
      return Response.json([{ Status: "Error", Message: "No records found", PostOffice: null }]);
    }
    assert.equal(url.searchParams.get("q"), office.Pincode + " India");
    return Response.json({ features });
  });
  assert.equal((await get()).status, 404);
  features.push({ properties: place });
  assert.deepEqual(await (await get()).json(), {
    locations: [{ city: "Town", region: "State", locality: "", source: "osm" }],
  });
  features.push({ properties: { ...place, city: "Different" } });
  assert.equal((await get()).status, 404);
});
