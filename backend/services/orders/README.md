# Orders

Day 3 local verification passed for Lifemac and LLP after Control Plane migration 019 and Orders migration 001. The live check created one pending smoke-test order per tenant and verified totals, retries, and isolation. Supply the same ORDERS_CHECKOUT_TOKEN to Orders and the Control Plane when recreating the containers.

Orders owns pending orders and immutable purchase snapshots in the Orders schema of
each enabled tenant database. Checkout supplies a finalized server-side purchase
snapshot after pricing validation. Prices are integers in the stated currency's minor units.
Line tax is the total tax for that line. Orders derives subtotal, tax and total from the snapshot.

- POST /api/v1/orders creates a PENDING_PAYMENT order. Send a UUID Idempotency-Key.
- GET /api/v1/orders/{order_id} retrieves an order for the internal Checkout caller.
- POST /api/v1/orders/{order_id}/confirm-cod promotes a COD order after Checkout commits inventory. It uses the same internal authorization as order creation.
- GET /api/v1/admin/orders lists orders for active tenant owners and administrators with keyset pagination.
- POST /api/v1/admin/orders/{order_id}/fulfilment advances confirmed COD orders through packing, dispatch, and delivery. POST /api/v1/admin/orders/{order_id}/collect-cash records collection separately after delivery.

Set `CHECKOUT_COD_TENANT_IDS` to a JSON array of enabled tenant UUIDs before recreating Checkout. Apply Orders migration 002 for each enabled tenant. Checkout saves the order before committing inventory and reports completion after Orders confirms it. A retry reuses the same order and reservation. A COD order whose reservation expires before commitment remains pending for reconciliation.
- Both routes require the internal Checkout token and a signed tenant context scoped to
  the orders-api audience and checkout channel. Checkout owns customer authentication and quote ownership.
- An identical retry returns the original order. A quote can produce one order even with
  a different key, and a key reused for a different quote returns 409.
- Creation commits the snapshot, request key and order.pending.v1 outbox record together.
  The event carries order and tenant IDs. A publisher and lifecycle transitions belong to the checkout and fulfilment increments.

## Code layout

- `api/` declares the endpoints and their Pydantic request and response schemas.
- `config/settings.py` reads runtime configuration from deployment environment variables.
- `core/security.py` verifies the Checkout credential and tenant-context JWT.
- `services/orders.py` coordinates order creation and retrieval. `domain.py` calculates the purchase snapshot.
- `repositories/postgres.py` owns PostgreSQL access and enforces idempotent writes in a transaction.
- `src/orders/migrations/runner.py` applies the versioned SQL in the service-level `migrations/` directory.

Production settings include ORDERS_CHECKOUT_TOKEN, TENANT_CONTEXT_SIGNING_SECRET,
ORDERS_DB_HOST, ORDERS_DB_PORT, and PROVISIONED_SECRETS_DIR. Run the standalone migration with `python -m orders.migrations.runner`. It uses
ORDERS_MIGRATOR_DATABASE_URL, ORDERS_SCHEMA, and ORDERS_RUNTIME_ROLE. Apply it using the tenant's
Orders migrator after provisioning the schema and roles. The runtime role has insert and read
grants only. Checkout must obtain its tenant context through the Control Plane integration.

Build with docker build -t commerce-orders:day3 backend/services/orders.
Run tests/test_orders.py in the built image with a disposable PostgreSQL DSN in ORDERS_TEST_DSN.

## Pre-dispatch cancellation

Apply Orders 005 and supply the same independent INVENTORY_CANCELLATION_TOKEN
to Orders and Inventory. The internal customer and authorised admin cancel
routes accept a reason. Only COD orders in PENDING_PAYMENT, CONFIRMED or PACKED can be cancelled
before cash collection. CANCEL_PENDING blocks dispatch while Orders restores
the original checkout reservation. Retry the same action after an outage.
The first actor and reason are preserved. CANCELLED and order.cancelled.v1
commit together. Ambiguous legacy checkout references need reconciliation.
There are no payment or refund operations.

## Returns and replacements

Orders migration 006 adds append-only return_history. Existing returns and
replacement requests start at REQUESTED. POST /api/v1/admin/orders/{order_id}/returns
accepts the purchased SKU and target stage. Only verified tenant staff may
approve or reject. Rejection requires a customer-visible reason. Approved
requests progress through PICKED_UP, RECEIVED and INSPECTED. Inspection
records HOLD or RESTOCK as a decision only. The order stays delivered.
No refunds, pickup bookings or inventory adjustments occur on those transitions.
Customer and staff order history expose the latest decision without staff IDs.
RESTOCK requires the tenant Catalogue to confirm a non-prescription general
product matching the original product ID and SKU using the staff session.
Configure CATALOGUE_API_INTERNAL_URL. On a missing reference or Catalogue
outage, choose HOLD or retry verification. Do not treat inspection as a refund.

After INSPECTED, submit COMPLETED to finish the full SKU line. Orders rechecks
the current Catalogue classification, manufacturer and pack information for
RESTOCK. Medicines and incomplete products must remain on HOLD. Configure
INVENTORY_RETURNS_TOKEN on both services. Inventory checks the committed
checkout, then commits replacement units and restores eligible stock atomically.
Retry COMPLETED after a timeout. A successful replacement creates one linked
CONFIRMED order and order.replacement.v1 event in the final Orders transaction.
No cash is due for this shipment. Pickup and receipt are manual confirmations.
If the original stock allocation cannot be matched or a batch is blocked,
leave the return pending for reconciliation. Do not manually duplicate stock.

Migration 007 supports WAITING_STOCK and REFUND_REQUESTED on replacements.
Deploy Inventory 005 first. Only an explicit shortage allows conversion. Retry
COMPLETED after replenishment or submit REFUND_REQUESTED for manual follow-up.
No transfer is performed. Admin order listing supports timestamp bounds
(start inclusive, end exclusive), status and descending created_at/id cursors.

## Failed delivery and return to origin

Apply Orders 008 after 007. Deploy the Inventory version that understands
replacement_shipment before processing a replacement return to origin.
The admin order page includes max_attempts (initially 3 per tenant). Admins
can POST max_attempts from 1 to 10 to /api/v1/admin/orders/delivery-policy.
A change applies to subsequent retry decisions, including existing shipments.

POST /api/v1/admin/orders/{order_id}/delivery accepts the displayed attempt
and an action. FAIL records a predefined reason. RETRY increments the attempt
and resumes dispatch. RETURN starts the trip back to the warehouse, RECEIVE
confirms physical receipt, INSPECT records a full SKU line as HOLD or RESTOCK
and COMPLETE reconciles stock. Supply the attempt when marking a retry delivered.
Only delivered COD orders allow cash collection.

The customer order view omits staff IDs and inspection decisions. Stock stays
outside saleable inventory until completion. If a multi-line update times out,
some eligible lines may already have been restored. Retry COMPLETE to reconcile
the remaining lines. Inventory deduplicates each committed shipment and SKU.
Inspection decisions are final. Ambiguous legacy stock references or product
changes require reconciliation. No courier booking or payment is performed.

## Phase 3 manual COD refunds

Apply migration 009 before starting this version. It queues historical eligible lines
as pending. Reconcile prior manual payments before approving any backfilled request.
A completed return or a replacement converted to a refund qualifies only after
delivery and recorded COD collection. The last prerequisite queues the request
in the same transaction. A replacement shipment, cancellation or RTO never qualifies.
The amount is the original full SKU quantity times its unit price plus line tax,
excluding delivery. Missing or ambiguous original amounts require manual review.

Tenant staff list the queue via GET /api/v1/admin/orders/refunds with an optional
stage, inclusive start, exclusive end and cursor. POST to the same path followed
by the refund UUID accepts a stage. Decline with REJECTED and a customer-facing
reason, or move from APPROVED to PROCESSING before making a manual payment.
Only the staff member who claimed processing can record COMPLETED with a
unique receipt reference. Use a public receipt ID. Never enter payment credentials
or account details. The service records staff actions and does not move money.

After an interrupted payment, reconcile the external receipt before retrying.
Refresh the queue first. An identical retry of the current step by the same
staff member is safe. If the original operator is unavailable, escalate for
reconciliation. There is no automatic takeover. Customer order responses
include the timeline and final reason or reference without staff identities.
