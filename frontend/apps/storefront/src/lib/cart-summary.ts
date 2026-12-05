import { resolveProductPrices } from "./pricing";
import type { ProductPrice } from "./types";

type Line = {
  product_id: string;
  variant_id: string | null;
  quantity: number;
  estimated_unit_price_cents: number;
  estimated_line_total_cents: number;
};

export async function withCartSummary(cart: { currency: string; lines: Line[]; estimated_subtotal_cents: number }) {
  if (!cart.lines.length) return cart;
  const prices = new Map<string, ProductPrice>();
  const ids = [...new Set(cart.lines.filter(line => !line.variant_id).map(line => line.product_id))];
  try {
    // Pricing accepts up to 100 product IDs per resolve request.
    for (let i = 0; i < ids.length; i += 100) {
      for (const price of await resolveProductPrices(ids.slice(i, i + 100), cart.currency)) {
        if (!price.variant_id && price.currency === cart.currency) prices.set(price.product_id, price);
      }
    }
  } catch {
    // Cart writes already committed. A missing estimate must not turn success into a retry.
    return cart;
  }
  const lines = cart.lines.map(line => {
    const price = prices.get(line.product_id);
    const matches = !line.variant_id && price && price.selling_price_minor === line.estimated_unit_price_cents
      && Number.isSafeInteger(price.mrp_minor) && price.mrp_minor >= price.selling_price_minor;
    return { ...line, line_mrp_minor: matches ? price.mrp_minor * line.quantity : null };
  });
  const complete = lines.every(line => Number.isSafeInteger(line.line_mrp_minor));
  const mrp = complete ? lines.reduce((sum, line) => sum + (line.line_mrp_minor ?? 0), 0) : null;
  return { ...cart, lines, mrp_total_minor: mrp, savings_minor: mrp === null ? null : mrp - cart.estimated_subtotal_cents };
}
