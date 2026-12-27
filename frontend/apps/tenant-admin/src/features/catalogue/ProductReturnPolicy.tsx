import { useEffect, useState } from "react";
import { getAccessToken } from "@/lib/keycloak";

async function returnPolicy(productId: string, days?: number, signal?: AbortSignal) {
  const response = await fetch("/api/tenant/orders/api/v1/admin/orders/return-policy/" + productId, {
    method: days === undefined ? "GET" : "PUT",
    cache: "no-store", signal,
    headers: { Authorization: "Bearer " + await getAccessToken(), "Content-Type": "application/json" },
    body: days === undefined ? undefined : JSON.stringify({ return_days: days }),
  });
  if (!response.ok) throw new Error("Could not access the return period.");
  return response;
}

export async function saveReturnPolicy(productId: string, data: FormData) {
  const days = data.get("return_days");
  if (days !== null && days !== data.get("original_days")) {
    await returnPolicy(productId, Number(days));
  }
}

export function ProductReturnPolicy({ productId }: { productId: string }) {
  const [days, setDays] = useState<number>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    returnPolicy(productId, undefined, controller.signal)
      .then(response => response.json())
      .then(policy => setDays(policy.return_days))
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [productId]);
  if (failed) return <small role="alert">Return period unavailable. It will stay unchanged.</small>;
  if (days === undefined) return <small>Loading return period...</small>;
  return <label>Return period (days)
    <input type="hidden" name="original_days" value={days} />
    <input type="number" name="return_days" min="0" max="365" required defaultValue={days} />
    <small>Counted from delivery. Enter 0 to disable returns.</small>
  </label>;
}
