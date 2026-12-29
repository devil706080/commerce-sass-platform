"use client";

import { useRouter } from "next/navigation";
import type { CatalogueCategory } from "@/lib/types";
import styles from "./home.module.css";

export function FeaturedFilters({ categories, category, sort, size }: {
  categories: CatalogueCategory[]; category: string; sort: string; size: number;
}) {
  const router = useRouter();
  return <form className={styles.filters} onChange={event => {
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (value) params.set(key, String(value));
    });
    router.push(`/?${params}#featured`);
  }}>
    <select aria-label="Featured category" name="category" defaultValue={category}>
      <option value="">All categories</option>
      {categories.map(item => <option key={item.id} value={item.slug}>{item.name}</option>)}
    </select>
    <select aria-label="Sort featured products" name="sort" defaultValue={sort}>
      <option value="">Featured</option>
      <option value="discount">Highest discount</option>
      <option value="low">Price: low to high</option>
      <option value="high">Price: high to low</option>
    </select>
    <select aria-label="Products per page" name="size" defaultValue={size}>
      {[5, 10, 20].map(n => <option key={n} value={n}>{n} per page</option>)}
    </select>
  </form>;
}
