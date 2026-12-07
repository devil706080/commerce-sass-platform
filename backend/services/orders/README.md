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
