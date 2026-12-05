const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const ts = require("typescript");

const src = readFileSync(join(__dirname, "../src/lib/cart-summary.ts"), "utf8");
const { outputText } = ts.transpileModule(src, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } });
function summary(resolveProductPrices) {
  const exports = {};
  new Function("require", "exports", outputText)(() => ({ resolveProductPrices }), exports);
  return exports.withCartSummary;
}
const cart = { currency: "INR", estimated_subtotal_cents: 9000, lines: [{
  product_id: "product", variant_id: null, estimated_unit_price_cents: 4500, quantity: 2, estimated_line_total_cents: 9000,
}] };
const price = {product_id: "product", currency: "INR", variant_id: null, mrp_minor: 6000, selling_price_minor: 4500};
test("quantity scales MRP and savings using the cart currency", async () => {
  const result = await summary(async (ids, currency) => {
    assert.deepEqual(ids, ["product"]); assert.equal(currency, cart.currency); return [price];
  })(cart);
  assert.equal(result.mrp_total_minor, 12000);
  assert.equal(result.lines[0].line_mrp_minor, 12000);
  assert.equal(result.savings_minor, 3000);
});
test("missing, changed and other-currency prices do not produce a discount", async () => {
  for (const rows of [[], [{...price, currency:"USD"}], [{...price, selling_price_minor: 4600}]]) {
    assert.equal((await summary(async () => rows)(cart)).savings_minor, null);
  }
});
test("pricing outage preserves the committed cart", async () => {
  assert.equal(await summary(async () => { throw Error("Unavailable"); })(cart), cart);
});
