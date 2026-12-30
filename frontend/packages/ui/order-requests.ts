export const refundStages = {
  PENDING: "Awaiting review",
  APPROVED: "Approved",
  REJECTED: "Declined",
  PROCESSING: "Payout in progress",
  COMPLETED: "Refund paid",
};
export type RefundStage = keyof typeof refundStages;

export type OrderRequest = {
  refund?: {
    stage: RefundStage;
    amount_minor: number;
    reason?: string | null;
    reference?: string | null;
    history: {stage: RefundStage; recorded_at: string}[];
  } | null;
  sku: string;
  kind: string;
  message: string;
  stage?: string | null;
  reason?: string | null;
  disposition?: string | null;
  replacement_id?: string | null;
  updated_at?: string | null;
};

const stages: Record<string, string> = {
  REQUESTED: "Awaiting review",
  APPROVED: "Approved for pickup",
  REJECTED: "Declined",
  PICKED_UP: "Picked up",
  RECEIVED: "Received for inspection",
  INSPECTED: "Inspected",
  WAITING_STOCK: "Awaiting replacement stock",
  REFUND_REQUESTED: "Refund requested (pending review)",
  COMPLETED: "Return processed",
};

export function requestStatus(item: OrderRequest) {
  if (item.refund) return "Refund: " + refundStages[item.refund.stage];
  if (item.replacement_id) return "Replacement ordered";
  return item.stage ? stages[item.stage] : "Feedback received";
}
