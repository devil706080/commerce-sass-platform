export type Cancellation = {
  status: string;
  cancellation_reason?: string | null;
  cancellation_actor?: string | null;
  cancelled_at?: string | null;
};

export function cancellation(order: Cancellation & { snapshot: { payment_method?: string } }) {
  const pending = order.status === "CANCEL_PENDING";
  const cancelled = order.status === "CANCELLED";
  const eligible = order.snapshot.payment_method === "COD"
    && ["PENDING_PAYMENT", "CONFIRMED", "PACKED"].includes(order.status);
  const message = pending ? "Cancellation pending. Dispatch is blocked."
    : cancelled ? "Cancelled" + (order.cancelled_at ? " on " + new Date(order.cancelled_at).toLocaleDateString() : "") : "";
  return { pending, eligible, notice: message && [message, order.cancellation_actor, order.cancellation_reason].filter(Boolean).join(" \u00b7 ") };
}
