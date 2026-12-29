import Link from "next/link";
import type { CatalogueCategory, TenantBrand } from "@/lib/types";

export function Footer({ brand, categories }: { brand: TenantBrand; categories: CatalogueCategory[] }) {
  return (
    <footer className="site-footer">
      <div className="shell footer-grid">
        <div>
          <Link href="/" className="brand footer-brand"><span className="brand-mark">{brand.shortName}</span><span>{brand.name}</span></Link>
          <p>Everyday care for you and your family.</p>
        </div>
        <div><h2>Shop</h2><Link href="/products">All products</Link>
          {categories.slice(0, 3).map(category =>
            <Link key={category.id} href={`/products?category=${encodeURIComponent(category.slug)}`}>{category.name}</Link>)}
        </div>
        <div><h2>My account</h2><Link href="/profile">My profile</Link><Link href="/orders">My orders</Link>
          {process.env.STOREFRONT_CART_ENABLED === "true" && <Link href="/wishlist">Wishlist</Link>}
        </div>
      </div>
      <div className="shell footer-bottom"><span>&copy; {new Date().getFullYear()} {brand.name}</span><a href="#main-content">Back to top &uarr;</a></div>
    </footer>
  );
}
