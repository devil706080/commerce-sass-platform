# Cart service

**Status:** Migrations 001 and 002 are deployed to Lifemac and LLP locally. The live
Storefront guest cart passed save, refresh, restore, quantity update and removal checks on Lifemac.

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

PATCH a line with either `{"quantity": 2}` or `{"saved_for_later": true}`. Send `false` to restore its stored quantity after publication, price and stock checks. Saved items appear in `saved_lines` and do not contribute to cart totals.

Add and line-update requests require an `Idempotency-Key`. Cart serializes mutations per cart
and records the key in the same transaction as the write. Prices returned by Cart are estimated;
Checkout must obtain an authoritative Pricing quote and Inventory reservation.

After Orders creates an order, Checkout calls
`POST /api/v1/carts/{cart_id}/complete-purchase` with the order ID and the
purchased line IDs and quantities. The route requires a signed Checkout
context. Cart verifies ownership and records the order ID in the same
transaction that adjusts the lines. Saved lines and unrelated additions
are preserved.

## Storefront integration

The browser uses `GET /api/v1/cart`, `POST /api/v1/cart/lines`, and
`PATCH/DELETE /api/v1/cart/lines/{line_id}`. The Storefront proxy uses a host-only HttpOnly
cookie for the guest cart and validates the origin of changes. The internal service is exposed
only on the Compose network. Product publication, price and stock come from service APIs
with signed contexts for the same tenant. The initial storefront supports base products.
Checkout merges the guest cart into the signed-in customer's cart.

Cart visibility is controlled by `STOREFRONT_CART_ENABLED`, which defaults to off for fresh
setups. To retain the enabled state when recreating the local Storefront, set
`$env:STOREFRONT_CART_ENABLED = 'true'` in the PowerShell session running Compose after tenant
Cart readiness has been verified.
