import Link from "next/link";

export type Address = {
  recipient: string; phone: string; address_line: string; city: string;
  postal_code: string; region: string; country_code: string;
};

export type CheckoutQuote = {
  id: string; currency: string; total_minor: number; delivery_minor: number;
  stage: string; order_id: string | null;
  payment_method?: "COD" | null;
  cod_confirmed?: boolean;
  lines: { name: string; quantity: number; line_total_minor: number }[];
};

export type CartEstimate = { currency?: string; estimated_subtotal_cents: number };

export function money(amount: number, currency: string) {
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(amount / 100);
}

export function CheckoutSummary({ quote, estimate, canEditCart }: {
  quote?: CheckoutQuote; estimate?: CartEstimate; canEditCart: boolean;
}) {
  const currency = quote?.currency ?? estimate?.currency;
  const subtotal = quote?.total_minor ?? estimate?.estimated_subtotal_cents;
  return <aside className="cart-summary" aria-label="Order summary">
    <h2>Summary</h2>
    <dl aria-live="polite">
      <div><dt>{quote ? "Subtotal" : "Estimated subtotal"}</dt><dd>{currency && subtotal != null ? money(subtotal, currency) : "Awaiting cart"}</dd></div>
      <div><dt>Delivery</dt><dd>{quote ? quote.delivery_minor === 0 ? "Free" : money(quote.delivery_minor, quote.currency) : "Awaiting quote"}</dd></div>
      <div className="summary-total"><dt>Total</dt><dd>{quote ? money(quote.total_minor + quote.delivery_minor, quote.currency) : "Awaiting quote"}</dd></div>
    </dl>
    {canEditCart && <Link className="checkout-edit" href="/cart">Edit cart</Link>}
  </aside>;
}
