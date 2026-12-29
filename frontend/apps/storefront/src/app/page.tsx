import { categoryIcon, icons } from "../../../../packages/ui/category-icons";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { ProductGrid } from "@/components/ProductGrid";
import { Hero } from "@/components/home/Hero";
import { FeaturedFilters } from "@/components/home/FeaturedFilters";
import styles from "@/components/home/home.module.css";
import { CatalogueUnavailableError, listCategories, listProducts } from "@/lib/catalogue";
import { pricesForProducts, PricingUnavailableError } from "@/lib/pricing";
import type { CatalogueCategory, CatalogueProduct, ProductPrice } from "@/lib/types";

type Filters = { category?: string; size?: string; page?: string; sort?: string };

function Categories({ categories }: { categories: CatalogueCategory[] }) {
  return <section id="categories" className={styles.block}>
    <div className={styles.heading}>
      <div><span className="eyebrow">Explore more</span><h2>Shop by Category</h2><p>Find the right care for every need.</p></div>
      <Link href="/products">View all <Icon name="arrow" /></Link>
    </div>
    <div className={styles.categories}>
      {categories.slice(0, 6).map(category => <Link key={category.id} href={`/products?category=${encodeURIComponent(category.slug)}`}>
        <img src={categoryIcon(category.slug, category.icon_key).src} alt="" />
        <strong>{category.name}</strong><span>Explore <Icon name="arrow"/></span>
      </Link>)}
    </div>
  </section>;
}

export default async function HomePage({ searchParams }: { searchParams: Promise<Filters> }) {
  const query = await searchParams;
  const size = query.size === "5" ? 5 : query.size === "20" ? 20 : 10;
  const sort = ["discount", "low", "high"].find(value => value === query.sort) ?? "";
  let categories: CatalogueCategory[] = [];
  let products: CatalogueProduct[] = [];
  let prices = new Map<string, ProductPrice>();
  let category = "";
  let failed = false;
  try {
    categories = await listCategories();
    category = categories.find(item => item.slug === query.category)?.slug ?? "";
    products = await listProducts(undefined, 20, category);
    if (products.length) prices = await pricesForProducts(products);
  } catch (error) {
    if (error instanceof CatalogueUnavailableError) failed = true;
    else if (!(error instanceof PricingUnavailableError)) throw error;
  }

  const discount = (item: CatalogueProduct) => prices.get(item.id)?.discount_percent ?? 0;
  const best = products.reduce<CatalogueProduct | undefined>((current, item) =>
    discount(item) > (current ? discount(current) : 0) ? item : current, undefined);
  const deal = best && { discount: discount(best), name: best.name, href: `/products/${best.id}` };
  const featured = [...products];
  if (sort) featured.sort((a, b) => {
    if (sort === "discount") return discount(b) - discount(a);
    const left = prices.get(a.id), right = prices.get(b.id);
    if (!left || !right) return Number(!left) - Number(!right);
    return (left.selling_price_minor - right.selling_price_minor) * (sort === "high" ? -1 : 1);
  });
  const pages = Math.ceil(featured.length / size);
  const page = Math.max(1, Math.min(pages, Math.floor(Number(query.page)) || 1));
  const href = (number: number) => `/?${new URLSearchParams({ category, sort, size: String(size), page: String(number) })}#featured`;

  return <div className={styles.home}>
    <Hero deal={deal} hasCategories={categories.length > 0} />
    <div className="shell">
      {categories.length > 0 && <Categories categories={categories} />}
      <div className={styles.promos}>
        <Link href={deal?.href ?? "/products"}>
          <img src={icons.vitamins.src} alt="" />
          <h2>Stay healthy<br/>this season</h2>
          <p>{deal ? `Save ${deal.discount}% on a featured pick` : "Browse everyday essentials"}</p>
          <span className={styles.cta}>{deal ? "View offer" : "Shop now"} <Icon name="arrow"/></span>
        </Link>
        <Link href="/products">
          <img src="/home/protection.webp" alt="" />
          <h2>Care for your family</h2><p>Explore the full range in one place.</p>
          <span className={styles.cta}>Explore products <Icon name="arrow"/></span>
        </Link>
      </div>
      <section id="featured" className={styles.block}>
        <div className={styles.heading}>
          <div><span className="eyebrow">Live catalogue</span><h2>Featured Essentials</h2><p>Top picks for your well-being.</p></div>
          <FeaturedFilters key={JSON.stringify([category, sort, size])} {...{categories, category, sort, size}} />
        </div>
        {failed || !products.length ? <div className="catalogue-state">
          <h3>{failed ? "Catalogue temporarily unavailable" : "No products available yet"}</h3>
          <Link href="/products">Browse catalogue</Link>
        </div> : <ProductGrid products={featured.slice((page - 1) * size, page * size)} prices={prices} />}
        {pages > 1 && <nav className={styles.pager} aria-label="Featured product pages">
          {page > 1 && <Link href={href(page - 1)} aria-label="Previous page">&larr;</Link>}
          {Array.from({ length: pages }, (_, i) => <Link key={i} href={href(i + 1)} aria-current={page === i + 1 ? "page" : undefined}>{i + 1}</Link>)}
          {page < pages && <Link href={href(page + 1)} aria-label="Next page">&rarr;</Link>}
        </nav>}
      </section>
    </div>
    <div className={styles.benefitBar}><div className="shell">
      <Link href="/profile"><Icon name="shield"/>Secure sign-in</Link>
      {process.env.STOREFRONT_CART_ENABLED === "true" && <>
      <Link href="/wishlist"><Icon name="heart"/>Saved favourites</Link>
      <Link href="/cart"><Icon name="cart"/>Review your cart</Link>
      </>}
      <Link href="/orders"><Icon name="bag"/>Order history</Link>
    </div></div>
  </div>;
}
