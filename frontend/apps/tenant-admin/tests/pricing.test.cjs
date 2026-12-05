const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');

function load(relative, mocks = {}) {
  const filename = path.resolve(__dirname, '..', relative);
  const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const instance = new Module(filename, module);
  instance.filename = filename;
  instance.paths = module.paths;
  instance.require = (name) => Object.hasOwn(mocks, name) ? mocks[name] : require(name);
  instance._compile(compiled, filename);
  return instance.exports;
}

test('money parsing preserves cents and rejects excess precision and overflow', () => {
  const { minorUnits, validCurrency } = load('src/lib/pricing.ts', { './keycloak': {} });
  assert.equal(minorUnits('0.29'), 29);
  assert.equal(minorUnits('123456789.99'), 12345678999);
  assert.equal(minorUnits('1.001'), null);
  assert.equal(minorUnits('-1'), null);
  assert.equal(minorUnits('90000000000000.01'), null);
  assert.equal(validCurrency('USD'), true);
  assert.equal(validCurrency('ZZZ'), false);
});

test('regular pricing ignores variants and stopped offers are ended', () => {
  const { regularPrice, hasActivePrice, scheduleState } = load('src/lib/pricing.ts', { './keycloak': {} });
  const base = { id: 'a', price_kind: 'BASE', variant_id: null, valid_from: '2026-01-01T00:00:00Z', valid_until: null, created_at: '2026-01-01T00:00:00Z' };
  const variant = { ...base, id: 'b', variant_id: 'variant', valid_from: '2026-02-01T00:00:00Z' };
  assert.equal(regularPrice([base, variant]).id, 'a');
  assert.equal(hasActivePrice([variant]), false);
  assert.equal(scheduleState({ ...base, price_kind: 'OFFER', stopped_at: '2026-02-01T00:00:00Z' }, new Date('2026-03-01')), 'ENDED');
});

test('pricing client uses short paths and preserves the supplied retry key', async () => {
  const originalFetch = global.fetch;
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return Response.json({ id: 'price' });
  };
  try {
    const { pricingApi } = load('src/lib/pricing.ts', { './keycloak': { getAccessToken: async () => 'test-token' } });
    await pricingApi.setBasePrice({ product_id: 'product', currency: 'USD' }, 'retry-key-123');
    assert.equal(requests[0].url, '/api/pricing/base-prices');
    assert.equal(requests[0].options.headers['Idempotency-Key'], 'retry-key-123');
    await pricingApi.editOffer('offer-id', { product_id: 'product', currency: 'USD' }, 'edit-key-123');
    assert.equal(requests[1].url, '/api/pricing/offers/offer-id');
    assert.equal(requests[1].options.method, 'PUT');
    assert.equal(requests[1].options.headers['Idempotency-Key'], 'edit-key-123');
  } finally { global.fetch = originalFetch; }
});

test('offer overlaps explain the conflict and server failures do not expose internals', async () => {
  const originalFetch = global.fetch;
  try {
    const { pricingApi } = load('src/lib/pricing.ts', { './keycloak': { getAccessToken: async () => 'test-token' } });
    global.fetch = async () => Response.json({ detail: 'Price schedule overlaps an existing schedule' }, { status: 409 });
    await assert.rejects(pricingApi.createOffer({}), /Edit that offer/);
    global.fetch = async () => new Response('Internal Server Error', { status: 500 });
    await assert.rejects(pricingApi.stopOffer('offer-id'), /changes were not confirmed/);
  } finally { global.fetch = originalFetch; }
});

test('tenant proxy forwards idempotency after host resolution and membership checks', async () => {
  const savedEnv = { ...process.env };
  const originalFetch = global.fetch;
  Object.assign(process.env, { PRICING_API_INTERNAL_URL: 'http://pricing', IDENTITY_API_INTERNAL_URL: 'http://identity', CONTROL_PLANE_INTERNAL_URL: 'http://control', TENANT_CONTEXT_BROKER_TOKEN: 'test-broker' });
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).startsWith('http://control/')) return Response.json({ token: 'signed-context' });
    if (String(url).startsWith('http://identity/')) return Response.json({ roles: ['tenant-admin'] });
    return Response.json({ id: 'saved-price' });
  };
  try {
    const { tenantProxy } = load('src/lib/server/tenant-proxy.ts');
    const request = new Request('http://tenant.example/api/pricing/base-prices', { method: 'PUT', headers: { host: 'admin.tenant.example', authorization: 'Bearer test-user', 'idempotency-key': 'retry-key-456', 'content-type': 'application/json' }, body: '{}' });
    request.nextUrl = new URL(request.url);
    const response = await tenantProxy(request, { params: Promise.resolve({ service: 'pricing', path: ['api', 'v1', 'base-prices'] }) });
    assert.equal(response.status, 200);
    assert.equal(calls[0].options.headers['X-Forwarded-Host'], 'admin.tenant.example');
    const target = calls.at(-1);
    assert.equal(target.url, 'http://pricing/api/v1/base-prices');
    assert.equal(target.options.headers.get('idempotency-key'), 'retry-key-456');
    assert.equal(target.options.headers.get('x-tenant-context'), 'signed-context');
    assert.equal(target.options.headers.get('authorization'), 'Bearer test-user');
  } finally {
    global.fetch = originalFetch;
    for (const key of Object.keys(process.env)) if (!Object.hasOwn(savedEnv, key)) delete process.env[key];
    Object.assign(process.env, savedEnv);
  }
});

test('tenant proxy denies failed membership before forwarding a pricing mutation', async () => {
  const savedEnv = { ...process.env };
  const originalFetch = global.fetch;
  Object.assign(process.env, { PRICING_API_INTERNAL_URL: 'http://pricing', IDENTITY_API_INTERNAL_URL: 'http://identity', CONTROL_PLANE_INTERNAL_URL: 'http://control', TENANT_CONTEXT_BROKER_TOKEN: 'test-broker' });
  let pricingCalls = 0;
  global.fetch = async (url) => {
    if (String(url).startsWith('http://control/')) return Response.json({ token: 'signed-context' });
    if (String(url).startsWith('http://identity/')) return Response.json({ detail: 'Not a member' }, { status: 403 });
    pricingCalls++;
    return Response.json({});
  };
  try {
    const { tenantProxy } = load('src/lib/server/tenant-proxy.ts');
    const request = new Request('http://tenant.example/api/pricing/base-prices', { method: 'PUT', headers: { host: 'admin.tenant.example', authorization: 'Bearer test-user' }, body: '{}' });
    request.nextUrl = new URL(request.url);
    const response = await tenantProxy(request, { params: Promise.resolve({ service: 'pricing', path: ['api', 'v1', 'base-prices'] }) });
    assert.equal(response.status, 403);
    assert.equal(pricingCalls, 0);
  } finally {
    global.fetch = originalFetch;
    for (const key of Object.keys(process.env)) if (!Object.hasOwn(savedEnv, key)) delete process.env[key];
    Object.assign(process.env, savedEnv);
  }
});
