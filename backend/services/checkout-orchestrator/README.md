# Checkout Orchestrator

**Status:** The Day 4 checkout is deployed locally. Both tenants passed the live storefront API checkout flow. The user verified the original address-to-pending-order journey in the UI.

## Bounded context and data ownership

Tenant checkout sessions, quote snapshots and saga coordination state. One Checkout schema per enabled tenant database.

## Initial capability scope

Coordinate price validation, stock reservation, order creation and payment flow through APIs/events.

## Workflow

`domain.py` defines durable stages. `services/checkout.py` coordinates quoting,
reservation, order creation and compensation. `repositories/postgres.py`
persists each step and scopes checkout sessions to their customer subject in
the selected tenant schema. The service-level migration owns schema changes.

Commerce adapters must reuse the checkout ID for downstream idempotency.
An uncertain order result leaves the session reserved for retry. A definitive
rejection persists the release step so a retry can resume compensation.
Signed tenant context and customer authentication must be verified before any
Checkout API invokes the workflow.

The local MVP uses free delivery for every tenant. Checkout persists a server-owned
delivery charge of zero in minor units. The Orders adapter must use that stored
value when creating the purchase snapshot. Tenant-configurable delivery pricing
and its admin controls are deferred.

## Internal API

POST /api/v1/checkouts validates a delivery address and creates or repeats a price
preview for a customer-owned cart. Supply a UUID Idempotency-Key, a signed storefront
tenant context for checkout-api, and a Keycloak customer access token with checkout-api
audience. Cart validates the same access token against its own cart-api audience.
GET /api/v1/checkouts/{id} returns the customer's session and price totals.

The optional delivery address field `phone` accepts 7–15 digits with an optional
leading plus. A supplied number travels with the order's delivery address.
Checkout responses include the frozen product name, quantity and line total
for each quoted item so the shopper reviews the same snapshot used by Orders.

Enable the checkout Compose profile after provisioning. Include checkout-api and
cart-api in the storefront client's OIDC audiences. Apply Control Plane migration 020
and run python -m checkout_orchestrator.migrations.runner for the tenant schema using
CHECKOUT_MIGRATOR_DATABASE_URL, CHECKOUT_SCHEMA, and CHECKOUT_RUNTIME_ROLE.

Inventory provides reservation and release endpoints on the dedicated checkout channel.
The gateway uses a stable checkout reference for each retry and rejects an expired
quote or reservation. Order confirmation and live rollout are still pending.

POST /api/v1/checkouts/{id}/confirm reserves stock and requests a pending order using
the stored quote and address. The Orders service rejects new orders after the
reservation deadline and returns an existing order when the same request is retried.
Local checkout uses catalog prices that include tax (CHECKOUT_TAX_MODE=included),
with no separate tax charge. Delivery remains free for the MVP.

Enable STOREFRONT_CHECKOUT_ENABLED after applying migrations 020 and 001, provisioning
the tenants, and configuring the shared ORDERS_CHECKOUT_TOKEN. Checkout remains on
the internal Docker network. The storefront hands the guest cart to the authenticated
customer through the Cart merge endpoint before requesting a quote.

POST /api/v1/customer-orders/{order_id}/cancel forwards a cancellation reason
to Orders with the authenticated customer subject and signed checkout context.
Orders owns eligibility and coordinates stock restoration.
