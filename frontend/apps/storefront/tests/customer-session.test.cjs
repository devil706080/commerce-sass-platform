const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const ts = require("typescript");

const source = readFileSync(join(__dirname, "../src/lib/customer-session.ts"), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
});

function page(storage, subject = "a", member = true) {
  const options = [];
  class Client {
    async init(config) {
      options.push(config);
      this.authenticated = true;
      this.token = "test";
      this.tokenParsed = { iss: "test", sub: subject, sid: "session" };
    }
    async updateToken() {}
    clearToken() { this.authenticated = false; this.token = undefined; }
  }
  const api = {};
  new Function("require", "exports", "sessionStorage", "process", outputText)(
    name => name === "keycloak-js" ? { __esModule: true, default: Client } : { customerMembership: async () => member },
    api, { getItem: key => storage.get(key), setItem: (k,v) => storage.set(k,v), removeItem: key => storage.delete(key) },
    { env: { NEXT_PUBLIC_KEYCLOAK_URL: "http://id.test", NEXT_PUBLIC_KEYCLOAK_REALM: "test", NEXT_PUBLIC_KEYCLOAK_CLIENT_ID: "shop" } },
  );
  return { ...api, options };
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
