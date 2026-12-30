import { getAccessToken } from "@/lib/keycloak";

const url = "/api/tenant/orders/api/v1/admin/orders";

export async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(url + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${await getAccessToken()}`, "Content-Type": "application/json" },
    ...(body && { body: JSON.stringify(body) }),
    cache: "no-store",
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Orders request failed.");
  return result;
}
