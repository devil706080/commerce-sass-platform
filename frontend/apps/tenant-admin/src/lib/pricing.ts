import { getAccessToken } from "./keycloak";

export type PriceSchedule = {
  id: string;
  product_id: string;
  variant_id: string | null;
  currency: string;
  mrp_minor: number;
  selling_price_minor: number;
  valid_from: string;
  valid_until: string | null;
  created_by_subject: string;
  created_at: string;
  price_kind: "BASE" | "OFFER" | "LEGACY";
  offer_label: string | null;
  stopped_at: string | null;
};

export type BasePriceInput = {
  product_id: string;
  variant_id: null;
  currency: string;
  mrp_minor: number;
  selling_price_minor: number;
};

export type OfferInput = BasePriceInput & { valid_from: string; valid_until: string; offer_label: string | null };

function detailMessage(detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (!item || typeof item !== "object" || !("msg" in item)) return "";
        const field = "loc" in item && Array.isArray(item.loc) ? item.loc.filter((part: unknown) => part !== "body").join(".") : "";
        return `${field ? `${field}: ` : ""}${String(item.msg)}`;
      })
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  return "Pricing request failed";
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  const response = await fetch(`/api/pricing${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      ...options.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    if (response.status >= 500) throw new Error("Pricing is temporarily unavailable. Your changes were not confirmed. Please retry.");
    const detail = detailMessage(body?.detail);
    throw new Error(detail.includes("overlaps") ? "This period overlaps an existing offer. Edit that offer or choose a different period." : detail);
  }
  return response.json() as Promise<T>;
}

export const pricingApi = {
  schedules: async (productId?: string) => {
    const schedules: PriceSchedule[] = [];
    for (let offset = 0; offset <= 10_000; offset += 100) {
      const query = new URLSearchParams({ limit: "100", offset: String(offset) });
      if (productId) query.set("product_id", productId);
      const page = await request<PriceSchedule[]>(`/prices?${query}`);
      schedules.push(...page);
      if (page.length < 100) return schedules;
    }
    throw new Error("Price history is too large to load. Contact support.");
  },
  setBasePrice: (input: BasePriceInput, key = crypto.randomUUID()) => request<PriceSchedule>("/base-prices", {
    method: "PUT",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(input),
  }),
  createOffer: (input: OfferInput, key = crypto.randomUUID()) => request<PriceSchedule>("/offers", {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(input),
  }),
  editOffer: (offerId: string, input: OfferInput, key = crypto.randomUUID()) => request<PriceSchedule>(`/offers/${encodeURIComponent(offerId)}`, {
    method: "PUT", headers: { "Idempotency-Key": key }, body: JSON.stringify(input),
  }),
  stopOffer: (offerId: string, key = crypto.randomUUID()) => request<PriceSchedule>(`/offers/${encodeURIComponent(offerId)}/stop`, {
    method: "POST", headers: { "Idempotency-Key": key },
  }),
};

export function minorUnits(value: string): number | null {
  const normalized = value.trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) return null;
  const [whole, fraction = ""] = normalized.split(".");
  const amount = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  return amount <= 9_000_000_000_000_000n ? Number(amount) : null;
}

export function formatPrice(amount: number, currency: string): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(amount / 100);
}

export function scheduleState(schedule: PriceSchedule, now = new Date()): "ACTIVE" | "SCHEDULED" | "ENDED" {
  if (schedule.stopped_at && new Date(schedule.stopped_at) <= now) return "ENDED";
  const start = new Date(schedule.valid_from);
  const end = schedule.valid_until ? new Date(schedule.valid_until) : null;
  if (start > now) return "SCHEDULED";
  if (end && end <= now) return "ENDED";
  return "ACTIVE";
}

export function regularPrice(schedules: PriceSchedule[]): PriceSchedule | undefined {
  return schedules.filter((item) => item.price_kind === "BASE" && item.variant_id === null)
    .sort((a, b) => b.valid_from.localeCompare(a.valid_from) || b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id))[0];
}

export function validCurrency(value: string): boolean {
  if (!/^[A-Z]{3}$/.test(value)) return false;
  return Intl.supportedValuesOf("currency").includes(value)
    && new Intl.NumberFormat(undefined, { style: "currency", currency: value }).resolvedOptions().maximumFractionDigits === 2;
}

export function priceInput(amount: number): string {
  return `${Math.trunc(amount / 100)}.${String(amount % 100).padStart(2, "0")}`;
}

export function hasActivePrice(schedules: PriceSchedule[], now = new Date()): boolean {
  return schedules.some((schedule) => schedule.variant_id === null && scheduleState(schedule, now) === "ACTIVE");
}
