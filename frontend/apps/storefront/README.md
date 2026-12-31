# Customer storefront

Tenant-branded public shopping experience. Tenant identity is resolved from the
Control Plane's verified domain mapping and published products come from the Catalogue public API.
Browser clients never select a tenant ID and never connect to a database.

## Local runtime

- Storefront: `http://lifemac.localhost:3002`
- Public catalogue API (server-side): `http://catalogue:8010`
- Sign-in: Keycloak Authorization Code + PKCE using the `storefront` client

The storefront server resolves the incoming hostname through the Control Plane's
public branding contract. It then uses its server-only broker credential to request
a short-lived `catalogue-api` context with `channel=storefront`; the token is sent
only on the internal Storefront-to-Catalogue request and is never returned to the browser.

The storefront reads public categories from the Catalogue API. A category is
customer-visible only when at least one published product is assigned to it;
empty and draft-only categories are intentionally hidden. The current catalogue
contract supplies published product identity and content. Active MRP and selling
prices come from the tenant-scoped Pricing API. The UI displays the service-provided
savings and discount percentage; it does not calculate or invent commercial values.
Cards and product details show the active offer label and load the first uploaded
product image through `/api/products/{id}/image`. The server checks the published
Catalogue references for the request tenant before fetching a WebP from Media.
External image URLs are not fetched. If a photo is missing, product cards and
details show a labelled illustration. Medicines use a neutral pharmacy bag.

## Homepage

The carousel uses shared artwork in `public/home`. Headings, links and offers
render separately so the page can follow the current tenant's theme and catalogue.
Customers can swipe or use the slide controls. Reduced motion disables autoplay.

The featured section shows up to 20 products at a time, with 10 per page by
default. Browse all opens the full catalogue. Cart and wishlist actions use the
same controls as the catalogue.

## Environment

| Variable | Purpose |
| --- | --- |
| `CATALOGUE_API_INTERNAL_URL` | Server-only Catalogue service base URL |
| `PRICING_API_INTERNAL_URL` | Server-only Pricing service base URL |
| `MEDIA_API_INTERNAL_URL` | Server-only Media service base URL |
| `CONTROL_PLANE_INTERNAL_URL` | Server-only Control Plane URL for verified tenant-domain resolution |
| `TENANT_CONTEXT_BROKER_TOKEN` | Server-only credential used to request short-lived Catalogue context; never expose with `NEXT_PUBLIC_` |
| `STOREFRONT_TRUST_PROXY_HEADERS` | Set to `true` only behind an ingress that strips and rewrites forwarded-host headers; local development uses the normal `Host` header |
| `NEXT_PUBLIC_KEYCLOAK_URL` | Browser-visible Keycloak origin |
| `NEXT_PUBLIC_KEYCLOAK_REALM` | Customer identity realm |
| `NEXT_PUBLIC_KEYCLOAK_CLIENT_ID` | OIDC public client ID |

## Commands

```powershell
pnpm --filter @commerce-saas/storefront typecheck
pnpm --filter @commerce-saas/storefront build
```

## Storefront product search

Configure SEARCH_API_INTERNAL_URL on the storefront server. Both /products?q=...
and GET /api/v1/search?q=... use the verified storefront host and request separate
Search and Catalogue contexts. Suggestions accept an optional category and return
up to five published products. Browser requests must never supply tenant IDs.

Results retain Search ranking, resolve up to eight live products per page and use
existing price, availability and review services. Next page uses the index cursor.
Use browser Back for previous results. Price sorting applies to the visible page.
Manufacturer is an exact filter on keyword searches with suggestions drawn from
the current page. If Search is unavailable, name/SKU search and category browsing
continue via Catalogue. Clear the manufacturer filter to use that fallback.

Run node --test tests/*.test.cjs and the typecheck script in this directory.
Before high traffic rollout, measure Catalogue calls per page and add a batch
published-product lookup if required. Search changes follow worker polling.

## Product photo gallery

Cards request the first supported Media photo in Catalogue order. Detail pages
select a photo using /api/products/{id}/image?image={catalogueImageId}.
The image route checks the published product's links on each request and
streams only tenant-scoped WebP content. Select thumbnails or use the arrow
keys to change photos. Open Zoom for full view, 2x and Fit. Escape closes it.

## Prescription submissions

Account > My prescriptions is available only after an authenticated customer history request succeeds. Submission requires explicit sharing. The page shows decisions on refresh. Requires Media 003, private routes and signed tenant clearance. Disabled by default. Decisions do not authorize checkout.

## Indian PIN lookup

Configure the storefront server with STOREFRONT_DEFAULT_COUNTRY (two uppercase
letters) and INDIA_POSTAL_API_URL (trusted HTTPS Postal PIN Code API base path).
Local Compose defaults to IN and https://api.postalpincode.in/pincode.
The default applies to new addresses across this deployment. Existing addresses
keep their country. Changes to a six-digit Indian PIN trigger a signed-in lookup.
When the postal directory has no record, INDIA_POSTAL_FALLBACK_URL optionally
points to a Photon search endpoint. Local Compose uses the public demo for
development. Set it to an empty string to disable, or configure a managed or
self-hosted instance for production. Only the PIN and country go to providers.
The fallback requires an exact postcode and country with a consistent city and
state. Its suggestions use [OpenStreetMap data](https://www.openstreetmap.org/copyright). Block is an editable city suggestion, and
the selected post office can be added to the street line. This does not verify
delivery coverage. If the service is unavailable, enter the details manually.

No lookup results are persisted. The per-instance limits are 30 calls per
customer per minute and 32 concurrent provider requests. Apply shared traffic
limits at ingress when running multiple replicas.

## Delivery progress

The shared OrderProgress component displays the latest order status. The tracker is read-only. Failed deliveries, cancellations and shipment returns keep their existing status views. The inbox signals changes without sharing order details. The page reads the current status through its existing orders API.
