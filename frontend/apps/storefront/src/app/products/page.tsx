import { ProductSearch } from "@/components/ProductSearch";
import type { Metadata } from "next";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { ProductGrid } from "@/components/ProductGrid";
import { CatalogueUnavailableError, listCategories } from "@/lib/catalogue";
import { pricesForProducts, PricingUnavailableError } from "@/lib/pricing";
import { discover, type Page } from "@/lib/search";
import { resolveTenantBrand } from "@/lib/tenant";
import type { CatalogueCategory, ProductPrice } from "@/lib/types";

export const metadata: Metadata = { title: "Catalogue" };

type SearchParams = { q?: string; category?: string; sort?: string; manufacturer?: string; cursor?: string };

export default async function ProductsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const brand = await resolveTenantBrand();
  const { q, category, sort, manufacturer, cursor } = await searchParams;
  const search = typeof q === "string" ? q.trim().slice(0, 100) : "";
  const categorySlug = typeof category === "string" && category.length <= 160 && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(category) ? category : undefined;
  const maker = search && typeof manufacturer === "string" ? manufacturer.trim().slice(0, 160) : "";
  const current = typeof cursor === "string" ? cursor : undefined;
  const href = (slug = "", next = "", filter = maker) => {
    const params = new URLSearchParams();
    if (search) params.set("q", search);
    if (slug) params.set("category", slug);
    if (filter) params.set("manufacturer", filter);
    if (sort === "price-asc" || sort === "price-desc") params.set("sort", sort);
    if (next) params.set("cursor", next);
    return `/products?${params}`;
  };
  let page: Page = { products: [] };
  let categories: CatalogueCategory[] = [];
  let prices = new Map<string, ProductPrice>();
  let unavailable = false;

  try {
    [page, categories] = await Promise.all([
      discover({ q: search, category: categorySlug, manufacturer: maker, cursor: current }),
      listCategories(),
    ]);
  } catch (error) {
    if (!(error instanceof CatalogueUnavailableError)) throw error;
    unavailable = true;
  }

  const { products, next, notice } = page;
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
      <div className="catalogue-header">
        <p className="eyebrow">{brand.name.toUpperCase()}</p>
        <h1>{search ? `Results for "${search}"` : categorySlug ? "Category collection" : "Explore our catalogue"}</h1>
      </div>
      <div className="catalogue-toolbar">
        <ProductSearch variant="catalogue" key={JSON.stringify([search, categorySlug])} initial={search} category={categorySlug} />
        {search && <Link className="clear-search" href="/products">Clear search</Link>}
      </div>
      {unavailable ? <EmptyState title="Catalogue temporarily unavailable" text="Please refresh in a moment." /> : (
        <div className="catalogue-layout">
          <aside className="catalogue-filters">
            <h2>Categories</h2>
            <Link className={!categorySlug ? "active" : ""} href={href()}>All products</Link>
            {categories.map((item) => <Link className={categorySlug === item.slug ? "active" : ""} href={href(item.slug)} key={item.id}>{item.name}</Link>)}
          </aside>
          <section className="catalogue-results">
            {search && <form className="maker-filter" action="/products">
              <input type="hidden" name="q" value={search} />
              {categorySlug && <input type="hidden" name="category" value={categorySlug} />}
              <label htmlFor="maker">Manufacturer</label>
              <input key={maker} id="maker" name="manufacturer" list="makers" defaultValue={maker}
                maxLength={160} placeholder="Exact manufacturer name" />
              <datalist id="makers">
                {[...new Set(products.map(p => p.manufacturer).filter(Boolean))].map(name =>
                  <option key={name} value={name ?? ""} />)}
              </datalist>
              <button type="submit">Filter</button>
              {maker && <Link href={href(categorySlug, "", "")}>Clear filter</Link>}
            </form>}
            {notice && <p className="search-note" role="status">{notice}</p>}
            <div className="results-bar">
              <strong>{products.length} product{products.length === 1 ? "" : "s"} on this page</strong>
              <form action="/products"><input type="hidden" name="q" value={search} /><input type="hidden" name="category" value={categorySlug ?? ""} /><input type="hidden" name="manufacturer" value={maker} />
                {current && <input type="hidden" name="cursor" value={current} />}
                <label htmlFor="catalogue-sort">Sort page</label><select id="catalogue-sort" name="sort" defaultValue={sort ?? "relevance"}><option value="relevance">Relevance</option><option value="price-asc">Price: low to high</option><option value="price-desc">Price: high to low</option></select><button type="submit">Apply</button></form>
            </div>
            {products.length === 0 ? <EmptyState title="No products found" text="Try a different search or browse the full catalogue." /> : <ProductGrid products={products} prices={prices} catalogue />}
            {(current || next) && <nav className="search-pages" aria-label="Product pages">
              {current && <Link prefetch={false} href={href(categorySlug)}>First page</Link>}
              {next && <Link prefetch={false} href={href(categorySlug, next)}>Next page</Link>}
            </nav>}
          </section>
        </div>
      )}
    </div>
  );
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="catalogue-state"><div className="feature-icon"><Icon name="search" /></div><h2>{title}</h2><p>{text}</p><Link href="/products">View all products</Link></div>;
}
