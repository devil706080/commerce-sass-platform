# Tenant administration console

**Status:** Catalogue, server-authoritative pricing and simplified inventory operations are implemented.

The tenant-specific console provides:

- Keycloak sign-in with tenant membership and role enforcement.
- A dashboard backed by real Catalogue and Inventory data.
- Category management with automatic URL slugs.
- Product creation with pricing, image, categories, opening stock and publishing.
- Product-level regular pricing, bounded offers, cancellation and immutable history inside Manage.
- A default `MAIN` location so staff do not need to configure warehouses.
- Simple stock receipts plus optional batch and expiry tracking.
- Low-stock, out-of-stock and expiry alerts.
- Advanced batch hold and recall controls kept outside the normal daily workflow.

Multiple locations and stock transfers are intentionally marked **Coming soon**. Orders,
customers, payments and revenue will be added only when their owning services provide
real data; the UI does not display placeholder business metrics.

## Ownership boundaries

The browser calls service APIs and never connects directly to a database. Catalogue owns
product content and category assignments. Inventory owns the default location, stock,
batches and reservations. Pricing owns MRP, selling prices, effective periods and quote inputs.
Media owns uploaded image files and metadata. A category is
customer-visible only when it contains a published product.

The browser calls the Tenant Admin BFF. The BFF resolves the verified hostname, requests a
short-lived `pricing-api` tenant context and forwards the staff access token. Broker and database
credentials never reach browser code. Product creation remains draft until Pricing and Inventory
setup succeeds; publishing is rejected by the UI when no active price exists.

## Product pricing workflow (2026-12-04)

Follow-up fixes: regular-price inputs now appear only while editing, with a saved-price summary
after success. Successful offer creation/edit clears and closes the offer form. Live/future offers
have an Edit action using Pricing's atomic replacement API; ended offers remain history-only.
Rapid duplicate submissions are blocked, conflicts explain the overlap, and list refresh failures
after a confirmed write are distinguished from write failures. Offer status refreshes locally
every 15 seconds; authoritative price selection remains server-side. Form typography uses normal
input weights and medium-weight labels/buttons.

Product creation saves a regular price through Pricing's `PUT /api/v1/base-prices`. Existing
products expose a pricing panel inside **Manage product & pricing**; the separate Pricing
navigation/workspace was removed. Regular pricing is saved independently from product details.
Offers have mandatory start/end dates, optional merchant labels and cancel/end controls. Date
inputs use the operator's device timezone and are submitted as UTC timestamps. The backend
authoritatively selects offers and returns to the current regular price after expiry.

The browser uses `/api/pricing/...`. These allowlisted routes delegate to the existing tenant
proxy in `src/lib/server/tenant-proxy.ts`, which resolves the verified hostname, checks Identity
membership and forwards the staff token, signed context and `Idempotency-Key`. Validation errors
include the field name. Offer history is paginated instead of silently stopping at 100 records.
Retry keys survive failed requests while the editor remains open and reset after success.

Currency is explicit and read from the saved regular price when editing; there is no hardcoded
tenant or default currency in this feature. Until tenant commerce settings are implemented, staff
must use the currency already supported by their storefront. This money-input implementation
supports currencies with two fractional digits; zero/three-digit currencies are rejected.
An incompatible regular-price change requires cancelling conflicting offers first. Use Edit offer
to replace an active/future offer atomically while preserving history. Custom offer badge rendering
in Storefront is a separate app increment.

Checks: `corepack pnpm --filter @commerce-saas/tenant-admin typecheck`, the Docker production build,
and `node --test tests/pricing.test.cjs` from this app directory. The latter covers exact decimal
parsing, default-product/variant separation, cancellation state, shorter paths, retry headers,
verified-host forwarding and membership denial.

## Source structure

```text
src/
  app/          Next.js routes and application styling
  components/   Shared presentation components
  features/     Dashboard, catalogue, inventory, authentication and tenant branding
  lib/          Typed API clients and Keycloak integration
```

## Product photos

Choose up to six JPEG, PNG or WebP files (5 MB each) in Create or Manage.
The first photo is primary. Reorder, replace or remove photos before saving.
Cancel discards the staged selection. The editor checks the original image list
before mutation and writes positions using Catalogue sort_order. Media owns bytes.
The limit is enforced in the UI. Existing APIs persist individual operations,
so concurrent saves are not atomic. After a partial failure, reopen Manage to
verify saved images before retrying. A creation upload failure leaves a draft.

## Prescription submissions

Prescriptions lists pending submissions for active TENANT_ADMIN members only. Reviewers can preview one pending image and record a final approval or rejection. Refresh to see incoming submissions. Requires Media 003, private routes and signed tenant clearance. Disabled by default. Decisions do not authorize checkout.

## Delivery progress

The shared OrderProgress component displays the latest order status. Only the next valid COD or replacement step is actionable. The existing fulfilment endpoint validates the transition. The inbox signals changes without sharing order details. The page reads the current status through its existing orders API.
