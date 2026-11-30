# Cart service

**Status:** Core tenant-scoped persistence, ownership and mutation APIs implemented and
verified in isolation. Runtime Catalogue/Inventory validation and Control Plane provisioning
are explicit integration gates and are not represented as complete.

## Ownership

Cart owns active guest/customer carts, cart lines, ownership tokens and idempotency records.
It does not own products, authoritative prices, stock reservations, orders or payments.

Guest tokens are high-entropy values returned only when a guest cart is created. Only their
SHA-256 hashes are stored. Authenticated carts are bound to the validated Keycloak `sub`.
Every request also requires a signed `cart-api` tenant context, which selects the tenant's
Cart database and prevents browser-controlled tenant routing.

## API

- `POST /api/v1/carts`
- `GET /api/v1/carts/{cart_id}`
- `POST /api/v1/carts/{cart_id}/lines`
- `PATCH /api/v1/carts/{cart_id}/lines/{line_id}`
- `DELETE /api/v1/carts/{cart_id}/lines/{line_id}`
- `DELETE /api/v1/carts/{cart_id}/lines`
- `POST /api/v1/carts/merge`

Line writes require an `Idempotency-Key`. Prices returned by Cart are explicitly estimated;
Checkout must obtain an authoritative Pricing quote and Inventory reservation.

## Integration gate

Before local deployment, reviewed service-to-service contracts are required for:

1. Cart provisioning and `cart-api` tenant-context issuance in the Control Plane.
2. A Catalogue internal read contract for published product/variant snapshots.
3. An Inventory internal availability contract with workload authentication.
4. A Pricing service quote contract; until then Cart totals remain estimates only.

These changes belong to their owning services and must be approved as separate increments.
