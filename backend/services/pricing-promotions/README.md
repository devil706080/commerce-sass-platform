# Pricing & Promotions

**Status:** Base-price scheduling and immutable server-authoritative quotes are implemented. The
Control Plane provisions tenant-specific Pricing schema/roles/secrets and issues `pricing-api`
contexts for Tenant Admin and Storefront. Downstream Cart/Storefront business integration remains
a separate approval gate.

## Bounded context and data ownership

Pricing owns tenant price schedules and immutable price quotes. It never owns product details,
stock, carts, orders, payments or jurisdiction-specific tax law. Cross-service resource IDs are
opaque references, not foreign keys into another service database.

## Implemented capability

- Tenant-owned product and variant price schedules with MRP/list price, selling price, currency,
  effective-from and optional effective-until.
- Integer minor-unit money only. Floating-point amounts are not accepted or stored.
- Server-derived savings amount and rounded whole-number discount percentage.
- Public batch price resolution for product cards and detail pages.
- Idempotent, immutable, expiring price quotes for Cart and Checkout.
- Tenant context audience/channel enforcement and Tenant Admin JWT authorization.
- No tenant-specific hostname, identifier, product, currency or credential in source code.

The Tenant Admin app now provides product-level MRP/selling-price schedule creation and history
using these APIs. Coupon rules, category campaigns, tax adapters, stacking policy and redemption
limits remain later Pricing increments.

## API contract

- `PUT /api/v1/offers/{offer_id}` — atomically replace an active/future offer. The original is
  ended and the replacement inserted in one transaction; failures leave the original active.
  Requires the same product/variant/currency and supports idempotent replay. Active edits take
  effect from server time, retaining earlier history. Ended/replaced offers reject stale edits.

Offer cancellation uses the resource advisory lock without `SELECT FOR UPDATE`: the runtime
identity deliberately lacks UPDATE permission on schedule history. Integration tests now execute
all Pricing commands under a non-superuser role with only schema USAGE and migration-granted
SELECT/INSERT privileges, including cancellation and edit rollback.

- `PUT /api/v1/base-prices` — append an immediately effective regular-price revision.
- `POST /api/v1/offers` — create a bounded offer with an optional plain-text label (60 characters).
- `POST /api/v1/offers/{offer_id}/stop` — cancel a future offer or end an active offer immediately.

All new writes require `Idempotency-Key`, validated staff authentication and signed tenant context.
Amounts use integer minor units and currency is explicit. Offers require the regular MRP and a
selling price no higher than the regular price. Labels are merchant-entered text, never HTML.
Offers take priority only during their half-open `[valid_from, valid_until)` window. After expiry
or cancellation, resolution uses the latest regular revision. Regular revisions and original
offers remain immutable; stops are appended separately with their actor and timestamp. Legacy
schedules remain preserved and serve as fallback when no new regular/offer price applies.

Resource advisory locks serialize regular revisions, offer creation and stops for the same
product/variant/currency. Conflicting offer windows are rejected. Regular revisions that would
invalidate outstanding offers are rejected until those offers are stopped. Quotes retain their
original totals. Resolved prices include nullable `offer_label` and `offer_ends_at` for badges.

Migration `002_regular_prices_and_offers.sql` adds schedule kind/label, a lookup index and an
append-only stop table. Runtime receives SELECT/INSERT only. Apply through this service's
migrator identity before deploying these code changes. No application tenant migration has been
executed during this increment and no business data has been converted automatically.

Tenant Admin product editing, header forwarding/shorter BFF paths, storefront badges and tenant
currency configuration remain pending increments. The existing UI still uses the legacy API.

PostgreSQL verification on Windows: run `tests/run_postgres_tests.ps1` from this service directory
after installing dev dependencies. It creates a randomly named, loopback-bound test PostgreSQL
container with an ephemeral password, runs tests, and removes only that container and its volumes.

High-traffic readiness still requires bounded connection pooling, deployment connection budgets
and measured load/latency tests. The current repository opens one connection per operation.

- `POST /api/v1/prices` — create an idempotent price schedule; Tenant Admin only.
- `GET /api/v1/prices` — list schedules, optionally filtered by product; Tenant Admin only.
- `POST /api/v1/prices/resolve` — resolve current display prices; Storefront channel only.
- `POST /api/v1/quotes` — persist an immutable, expiring quote; Storefront channel only.
- `GET /health` — process liveness without a database query.

All data endpoints require a short-lived `pricing-api` tenant context. Admin routes additionally
require a validated RS256 Keycloak access token with the configured audience and tenant-admin role.
The service never accepts a tenant ID as database-routing authority.

## Security and operational rules

- One tenant database with a dedicated Pricing schema and service-specific roles.
- Runtime credentials receive table DML only; the migrator owns DDL.
- Browser amounts, discount percentages and totals are never authoritative.
- Price schedule overlap is serialized and rejected inside the database transaction.
- Quote retries require the same idempotency key and identical request body.
- Secret references resolve only from the read-only provisioned-secret volume.

## Local verification

From this directory run `uv sync --locked --group dev`, then `uv run ruff check src tests`,
`uv run mypy src`, and `uv run pytest -q`. Migration execution requires the service-specific
migrator identity; the runtime identity cannot apply DDL.
