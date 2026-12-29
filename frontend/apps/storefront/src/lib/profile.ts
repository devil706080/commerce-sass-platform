import type { Address } from "@/components/CheckoutDetails";
import { customerAccessToken } from "./customer-session";

export type SavedAddress = { id: string; label: string; is_default: boolean; address: Address };
export type Profile = { name: string | null; phone: string | null; email: string; addresses: SavedAddress[] };
export const emptyAddress: Address = {
  recipient: "", phone: "", address_line: "", city: "", region: "", postal_code: "", country_code: "",
};

export function newAddress(): Address {
  const country = document.body.dataset.defaultCountry?.toUpperCase() ?? "";
  return { ...emptyAddress, country_code: /^[A-Z]{2}$/.test(country) ? country : "" };
}

export function normalizePhone(value: string) {
  const phone = value.replace(/[ ()-]/g, "");
  if (phone && !/^[+]?[0-9]{7,15}$/.test(phone)) throw new Error("Use 7 to 15 digits for your phone number.");
  return phone;
}

export async function profileRequest(path = "profile", method = "GET", data?: unknown): Promise<Profile> {
  const token = await customerAccessToken();
  const response = await fetch(`/api/v1/customers/me/${path}`, {
    method, cache: "no-store", body: JSON.stringify(data),
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  });
  if (response.status === 422) throw new Error("Check the required fields and phone number.");
  if (!response.ok) throw new Error("Could not access your account. Refresh and try again.");
  return response.json();
}
