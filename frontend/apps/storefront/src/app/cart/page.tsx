import { notFound } from "next/navigation";
import { CartContents } from "@/components/CartActions";

export default function CartPage() {
  if (process.env.STOREFRONT_CART_ENABLED !== "true") notFound();
  return <section className="shell shop-page">
    <h1 className="page-title">Shopping cart</h1>
    <CartContents checkoutEnabled={process.env.STOREFRONT_CHECKOUT_ENABLED === "true"} />
  </section>;
}
