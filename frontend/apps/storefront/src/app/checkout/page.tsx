import { notFound } from "next/navigation";
import { CheckoutForm } from "@/components/CheckoutForm";

export default function CheckoutPage() {
  if (process.env.STOREFRONT_CHECKOUT_ENABLED !== "true") notFound();
  return <section className="shell shop-page checkout-page">
    <h1 className="page-title">Checkout</h1>
    <CheckoutForm />
  </section>;
}
