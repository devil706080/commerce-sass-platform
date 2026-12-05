export type CatalogueProduct = {
  id: string;
  sku: string;
  name: string;
  description: string | null;
  price_cents: number;
  published: boolean;
};

export type CatalogueCategory = {
  id: string;
  name: string;
  slug: string;
  description: string | null;
};

export type ProductPrice = {
  product_id: string;
  variant_id: string | null;
  currency: string;
  mrp_minor: number;
  selling_price_minor: number;
  savings_minor: number;
  discount_percent: number;
  price_schedule_id: string;
  offer_label?: string | null;
};

export type TenantBrand = {
  name: string;
  shortName: string;
  hostname: string;
  themeKey: string;
  logoMediaId: string | null;
  primary: string;
  primaryDark: string;
  accent: string;
  surface: string;
};
