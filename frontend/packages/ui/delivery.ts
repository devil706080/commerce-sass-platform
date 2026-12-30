export type DeliveryEvent = {
  action: "FAIL" | "RETRY" | "RETURN" | "RECEIVE" | "INSPECT" | "COMPLETE";
  attempt: number;
  recorded_at: string;
  reason?: string;
  sku?: string;
  disposition?: "HOLD" | "RESTOCK";
};

export const deliveryStatuses: Record<string, string> = {
  DELIVERY_FAILED: "Delivery unsuccessful",
  RTO_IN_TRANSIT: "Returning to warehouse",
  RTO_RECEIVED: "Received at warehouse",
  RTO_COMPLETED: "Returned to sender",
};

export function describeDelivery(event: DeliveryEvent) {
  switch (event.action) {
    case "FAIL": return `Attempt ${event.attempt} unsuccessful - ${event.reason}`;
    case "RETRY": return `Delivery attempt ${event.attempt + 1} started`;
    case "RETURN": return deliveryStatuses.RTO_IN_TRANSIT;
    case "RECEIVE": return deliveryStatuses.RTO_RECEIVED;
    case "COMPLETE": return deliveryStatuses.RTO_COMPLETED;
    case "INSPECT": return `${event.sku} - ${event.disposition === "HOLD" ? "Keep out of stock" : "Approved for restocking"}`;
  }
}
