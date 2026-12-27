import { notFound } from "next/navigation";
import { CartContents } from "@/components/CartActions";

export default function WishlistPage() {
  if (process.env.STOREFRONT_CART_ENABLED !== "true") notFound();
  return <section className="shell shop-page">
    <h1 className="page-title">Wishlist</h1>
    <CartContents saved />
  </section>;
}
