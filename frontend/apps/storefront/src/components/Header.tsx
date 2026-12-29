import { ProductSearch } from "@/components/ProductSearch";
import { CartLinks } from "./CartActions";
import { AccountMenu } from "./AccountMenu";
import Link from "next/link";
import type { CatalogueCategory, TenantBrand } from "@/lib/types";
import { Icon } from "./Icon";

export function Header({ brand, categories }: { brand: TenantBrand; categories: CatalogueCategory[] }) {
  return (
    <header className="site-header">
      <div className="announcement"><Icon name="shield"/> Secure shopping from {brand.name}</div>
      <div className="header-main shell">
        <details className="mobile-menu">
          <summary aria-label="Open navigation"><Icon name="menu" /></summary>
          <nav>{categories.map((category) => <Link key={category.id} href={`/products?category=${encodeURIComponent(category.slug)}`}>{category.name}</Link>)}</nav>
        </details>
        <Link href="/" className="brand" aria-label={`${brand.name} home`}>
          <span className="brand-mark">{brand.shortName}</span>
          <span>{brand.name}</span>
        </Link>
        <div className="delivery"><Icon name="shield" /><span>Verified storefront<small>{brand.hostname}</small></span></div>
        <ProductSearch variant="header" />
        <nav className="header-actions" aria-label="Customer actions">
          <AccountMenu />
          {process.env.STOREFRONT_CART_ENABLED === "true" && <CartLinks />}
        </nav>
      </div>
      <nav className="category-nav" aria-label="Product categories">
        <div className="shell category-nav-inner">
          {categories.slice(0, 8).map((category) => <Link key={category.id} href={`/products?category=${encodeURIComponent(category.slug)}`}>{category.name}</Link>)}
          <Link href="/products" className="catalogue-pill">Browse all <Icon name="arrow" /></Link>
        </div>
      </nav>
    </header>
  );
}
