# Pricing & Promotions

**Status:** Base-price scheduling and immutable server-authoritative quote increment implemented in
isolation. Control Plane provisioning and downstream Cart/Storefront integration remain separate
approval gates.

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

Coupon rules, category campaigns, tax adapters, stacking policy, redemption limits and Tenant Admin
screens are later Pricing increments.

## API contract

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
