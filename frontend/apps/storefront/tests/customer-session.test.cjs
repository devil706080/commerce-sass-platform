const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const ts = require("typescript");

const source = readFileSync(join(__dirname, "../src/lib/customer-session.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});

function page(storage, subject = "a", member = true, provider) {
  const options = [];
  const checks = [];
  class Client {
    async init(config) {
      options.push(config);
      this.authenticated = true;
      this.token = "test";
      this.tokenParsed = { iss: "test", sub: subject, sid: "session", identity_provider: provider };
    }
    async updateToken() {}
    clearToken() { this.authenticated = false; this.token = undefined; }
  }
  const api = {};
  new Function("require", "exports", "sessionStorage", "process", outputText)(
    name => name === "keycloak-js" ? { __esModule: true, default: Client } : { customerMembership: async (_, register = false) => { checks.push(register); return member; } },
    api, { getItem: key => storage.get(key), setItem: (k,v) => storage.set(k,v), removeItem: key => storage.delete(key) },
    { env: { NEXT_PUBLIC_KEYCLOAK_URL: "http://id.test", NEXT_PUBLIC_KEYCLOAK_REALM: "test", NEXT_PUBLIC_KEYCLOAK_CLIENT_ID: "shop" } },
  );
  return { ...api, options, checks };
}

test("Account and Checkout reuse one client; reload only resumes a previously verified session", async () => {
  const storage = new Map();
  const account = page(storage);
  const first = await account.customerSession();
  assert.equal(first, "ready");
  assert.equal(await account.customerSession(), first);
  assert.deepEqual(account.options.map(o => o.onLoad), [undefined]);
  const reload = page(storage);
  assert.equal(await reload.customerSession(), "ready");
  assert.equal(reload.options[0].onLoad, "check-sso");
  const otherAccount = page(storage, "b");
  assert.equal(await otherAccount.customerSession(), "guest");
  assert.equal(storage.size, 0);
});

test("revoked membership cannot resume checkout", async () => {
  const storage = new Map();
  await page(storage).customerSession();
  assert.equal(await page(storage, "a", false).customerSession(), "denied");
  assert.equal(storage.size, 0);
});

test("Google registration needs explicit local intent and a Google session", async () => {
  const key = "storefront.signup.pending";
  const storage = new Map([[key, "google"]]);
  const google = page(storage, "new", true, "google");
  await Promise.all([google.customerSession(), google.customerSession()]);
  assert.deepEqual(google.checks, [true, false, false]);
  assert.equal(storage.has(key), false);
  const resume = page(storage, "new", true, "google");
  await resume.customerSession();
  assert.deepEqual(resume.checks, [false]);
  const password = page(new Map([[key, "google"]]));
  await password.customerSession();
  assert.deepEqual(password.checks, [false]);
});

test("Email registration is explicit and does not repeat on ordinary sign-in", async () => {
  const storage = new Map([["storefront.signup.pending", "register"]]);
  const signup = page(storage);
  await signup.customerSession();
  assert.deepEqual(signup.checks, [true, false]);
  const login = page(storage);
  await login.customerSession();
  assert.deepEqual(login.checks, [false]);
});
