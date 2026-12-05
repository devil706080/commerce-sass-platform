import type { Metadata } from "next";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { ProductCard } from "@/components/ProductCard";
import { CatalogueUnavailableError, listCategories, listProducts } from "@/lib/catalogue";
import { pricesForProducts, PricingUnavailableError } from "@/lib/pricing";
import { resolveTenantBrand } from "@/lib/tenant";
import type { CatalogueCategory, CatalogueProduct, ProductPrice } from "@/lib/types";

export const metadata: Metadata = { title: "Catalogue" };

type ProductSearch = { q?: string; category?: string; sort?: string };

export default async function ProductsPage({ searchParams }: { searchParams: Promise<ProductSearch> }) {
  const brand = await resolveTenantBrand();
  const { q, category, sort } = await searchParams;
  const search = typeof q === "string" ? q.trim().slice(0, 100) : "";
  const categorySlug = typeof category === "string" && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(category) ? category : undefined;
  let products: CatalogueProduct[] = [];
  let categories: CatalogueCategory[] = [];
  let prices = new Map<string, ProductPrice>();
  let unavailable = false;

  try {
    [products, categories] = await Promise.all([
      listProducts(search || undefined, 48, categorySlug),
      listCategories(),
    ]);
  } catch (error) {
    if (!(error instanceof CatalogueUnavailableError)) throw error;
    unavailable = true;
  }

  if (products.length > 0) {
    try {
      prices = await pricesForProducts(products);
    } catch (error) {
      if (!(error instanceof PricingUnavailableError)) throw error;
    }
  }

  if (sort === "price-asc" || sort === "price-desc") {
    products.sort((left, right) => {
      const leftPrice = prices.get(left.id)?.selling_price_minor ?? Number.MAX_SAFE_INTEGER;
      const rightPrice = prices.get(right.id)?.selling_price_minor ?? Number.MAX_SAFE_INTEGER;
      return sort === "price-asc" ? leftPrice - rightPrice : rightPrice - leftPrice;
    });
  }

  return (
    <div className="catalogue-page shell">
      <nav className="breadcrumbs" aria-label="Breadcrumb"><Link href="/">Home</Link><span>/</span><span>Catalogue</span></nav>
      <div className="catalogue-header"><div><p className="eyebrow">{brand.name.toUpperCase()}</p><h1>{search ? `Results for “${search}”` : categorySlug ? "Category collection" : "Explore our catalogue"}</h1><p>{search || categorySlug ? `${products.length} published product${products.length === 1 ? "" : "s"} found.` : "Browse all products currently published by this store."}</p></div></div>
      <div className="catalogue-toolbar">
        <form action="/products" role="search"><Icon name="search" /><label className="sr-only" htmlFor="catalogue-search">Search catalogue</label><input id="catalogue-search" name="q" defaultValue={search} maxLength={100} placeholder="Search by product name or description" /><button type="submit">Search</button></form>
        {search && <Link className="clear-search" href="/products">Clear search</Link>}
      </div>
      {unavailable ? <EmptyState title="Catalogue temporarily unavailable" text="Please refresh in a moment." /> : (
        <div className="catalogue-layout">
          <aside className="catalogue-filters">
            <h2>Categories</h2>
            <Link className={!categorySlug ? "active" : ""} href={search ? `/products?q=${encodeURIComponent(search)}` : "/products"}>All products</Link>
            {categories.map((item) => <Link className={categorySlug === item.slug ? "active" : ""} href={`/products?category=${encodeURIComponent(item.slug)}${search ? `&q=${encodeURIComponent(search)}` : ""}`} key={item.id}>{item.name}</Link>)}
          </aside>
          <section className="catalogue-results">
            <div className="results-bar">
              <strong>{products.length} product{products.length === 1 ? "" : "s"} found</strong>
              <form action="/products"><input type="hidden" name="q" value={search} /><input type="hidden" name="category" value={categorySlug ?? ""} /><label htmlFor="catalogue-sort">Sort by</label><select id="catalogue-sort" name="sort" defaultValue={sort ?? "relevance"}><option value="relevance">Relevance</option><option value="price-asc">Price: low to high</option><option value="price-desc">Price: high to low</option></select><button type="submit">Apply</button></form>
            </div>
            {products.length === 0 ? <EmptyState title="No products found" text="Try a different search or browse the full catalogue." /> : <div className="product-grid catalogue-products">{products.map((product) => <ProductCard key={product.id} product={product} price={prices.get(product.id) ?? null} />)}</div>}
          </section>
        </div>
      )}
    </div>
  );
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="catalogue-state"><div className="feature-icon"><Icon name="search" /></div><h2>{title}</h2><p>{text}</p><Link href="/products">View all products</Link></div>;
}
