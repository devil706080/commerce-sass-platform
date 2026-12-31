# Commerce SaaS Platform

A generic white-label, multi-tenant commerce SaaS platform. Lifemac Pharma is tenant one, not the platform identity. The repository is a monorepo with separate frontend and backend workspaces; each backend service has independent dependencies, data ownership, migrations, tests and a Docker build/release boundary.

## Start here

1. Read `AGENTS.md`.
2. Read `docs/product/PRD.md`.
3. Read `docs/architecture/PHASE_0_1_DELIVERY_BLUEPRINT.md` (or the split Phase 0/Phase 1 docs).
4. If the extracted folder has no `.git` directory, run `git init` once. Then complete the **Phase 1A local developer foundation** using `docs/runbooks/LOCAL_SETUP.md`. This starts only PostgreSQL and Redis.
5. Ask Codex to run `docs/agent-prompts/PHASE_1A_LOCAL_FOUNDATION.md` as a verification-only task.
6. After you review the real results and approve, use `docs/agent-prompts/PHASE_1B_PLATFORM_CONTROL_PLANE.md` to implement only the Platform Control Plane.

Do not let Codex generate all services or all frontend applications at once. Phase 0's technical baseline is prepared; human sign-off and unresolved business/compliance decisions remain open.

## Repository layout

```text
frontend/                 # Storefront, tenant-admin, platform-console and UI-only packages
backend/                  # Independent FastAPI microservices, contracts and tests
infra/local/              # Docker Compose dependencies for local development
docs/                     # PRD, architecture, ADRs, runbooks and Codex prompts
quality/                  # Cross-app E2E, visual and security checks
scripts/                  # Repository-local developer helpers
```

## Local environment scope

Default Compose services: PostgreSQL 18.7 and Redis 8.10.3. RabbitMQ 4.4.0 is optional under the `messaging` profile. Kafka is deferred until a specific event-streaming use case is approved. No application microservice, frontend, public ingress, cloud resource or AI workload is started by the default local setup.

## Key architecture rules

- Tenant business data: database-per-tenant-per-service; provision only enabled tenant/service pairs.
- Control-plane database: platform metadata only; no customer, catalogue, order, inventory or payment source-of-truth records.
- A service can access only its own service databases. Never query another service's database.
- PostgreSQL `PUBLIC` must not retain `CONNECT` or `TEMPORARY` privileges on tenant databases.
- Browser-supplied tenant IDs are not trusted for routing or authorization.
- Payment collection is PSP-hosted/tokenized. PAN/CVV never enter the application; masking is display-only.
- Local Docker Compose is a development dependency stack. One EC2 host later is a pilot, not HA.

## Useful commands (PowerShell)

```powershell
python .\scripts\bootstrap_local.py
git check-ignore .env
docker compose --env-file .env -f .\infra\local\compose.yaml config --quiet
docker compose --env-file .env -f .\infra\local\compose.yaml up -d postgres redis
docker compose --env-file .env -f .\infra\local\compose.yaml ps
```

Read the runbook before running commands. Do not run `docker compose down -v` unless you intentionally want to delete all local database/cache data.

## Seven-day purchasing MVP tracker

**Local purchasing MVP — Complete (7 of 7 milestones).**

The MVP covers browsing, cart, checkout, cash on delivery, and tenant admin order handling with manual fulfilment. Each day is a delivery target. Update its status and record the verification result as work progresses.

| Day | Milestone | Status | Verification or exit check |
| --- | --- | --- | --- |
| 1 | Stabilize local startup and finish storefront product cards and images | Complete | Both admin UIs, Keycloak, and both local storefronts responded. Storefront build, type check, and three image-route tests passed. Product image display was confirmed by the user in the UI. |
| 2 | Connect Cart to Catalogue, Pricing, and Inventory, then build the cart UI | Complete (local MVP, UI approved) | Migrations 001 and 002 applied; runtime isolation checks passed for both local tenants. Live Storefront API add, quantity update, remove, duplicate retry, cross-origin denial, and cross-tenant denial passed. Both cart pages returned HTTP 200. Live browser checks passed for desktop alignment, mobile layout, add, quantity updates, save for later, reload, restore and removal on Lifemac. Cart layout approved in user review. |
| 3 | Build the Orders service and immutable purchase snapshots | Complete (local MVP) | Control Plane migration 019 and Orders migration 001 deployed. Live checks passed on Lifemac and LLP for purchase snapshots, idempotent retries, runtime permissions, and cross-tenant denial. |
| 4 | Build checkout with address capture and stock reservation | Complete (local MVP) | User verified the Day 4 purchasing flow in the UI before the checkout layout update. Control Plane 020 and Checkout 001 deployed. Live storefront API checks passed on Lifemac and LLP for Keycloak sign-in, cart handoff, quote, free delivery, pending order, idempotent retry, and cross-tenant denial. Stock release after a confirmed rejection was tested in isolation. |
| 5 | Enable cash on delivery and tenant admin order handling | Complete (local MVP, UI verified) | Orders 002 applied to Lifemac and LLP. Two successive Lifemac COD purchases passed through the deployed storefront with Keycloak sign-in. Each quote contained only its intended item, retries returned the original orders, and saved items survived checkout. Signed-in staff listed and fulfilled both orders, recorded cash after delivery, and were denied list and mutation access on LLP. The user confirmed Day 5 works in the UI. |
| 6 | Run end-to-end tests and fix failures | Complete (local MVP) | Live API verification covered the COD purchase and staff fulfilment flow on both tenants, with the Day 5 browser walkthrough confirmed by the user. The LLP test rejected excess quantity and blocked confirmation when stock was reserved after quoting. Releasing that hold let the same checkout succeed. Confirmation retry left a single order and a one-unit stock deduction, with saved items preserved. Signed-in staff isolation passed in both directions across the two runs, and a shopper enrolled only in LLP was denied access to Lifemac's cart. All 14 Storefront tests and 13 Checkout tests passed, along with Storefront type checking. |
| 7 | Verify deployment and complete MVP acceptance | Complete (local MVP) | Compose configuration and all 18 running containers verified. All 23 HTTP smoke checks passed. Storefront flags, COD tenant IDs, and the shared Checkout credential were persisted in ignored local configuration and verified against the running deployment. The [purchasing runbook](docs/runbooks/LOCAL_SETUP.md#purchasing-mvp-on-the-provisioned-local-stack) records the walkthrough, Day 5 browser confirmation, and live API verification. |

Online payment, reviews, wishlist, and advanced analytics are outside the seven-day MVP baseline.

### Pharmacy platform follow-up tracker

| Milestone | Status | Completion check |
| --- | --- | --- |
| My Orders and customer tracking | Implemented locally; browser acceptance pending | Storefront and Tenant Admin production builds passed. All 14 storefront regression tests passed. Rollback-only database checks passed in both local tenants for customer ownership, search, unshipped filtering, return/replacement conflicts and saved feedback. Signed-in browser acceptance and direct-link cross-tenant verification remain open. |
| Product entry and storefront cards | Implemented locally, signed-in acceptance pending | Inventory 004 applied to both local tenants. New stock defaults to simple quantity. Admins can enable batch setup in Inventory. Storefront cards use bulk availability and product-only ratings. Tests passed for Inventory (21), Orders (3), Checkout (13) and Storefront (14). Verify creation and preference changes through both signed-in admin portals. |
| Product image management and gallery | Implemented locally, signed-in multi-file save pending | Tenant Admin supports six photos, primary selection, ordering and removal. Storefront supports thumbnails and zoom. Verified component interactions at 360px and 1366px, live mobile zoom and cross-tenant denial. |
| Medicine catalogue and search enhancements | In progress | Pharmacy fields added to Catalogue, Tenant Admin and storefront. 20 Catalogue tests and both frontend type checks passed. Advanced storefront search verified locally. Check pharmacy migration coverage during new tenant onboarding. |
| Prescription review | Pending approved scope | Private Media document storage tested in isolation. Real uploads, staff review and restricted purchases remain disabled. |
| Delivery and after-sales | Planned | Customers can check serviceability, track delivery and follow cancellation or return requests. |
| Tenant-configured online payments | Planned | Verify payment confirmation, refunds and reconciliation per tenant. |
| SaaS operational readiness | Planned | Verify staff permissions, audit history, tenant restore and concurrent workload targets. |





2. What is still pending

| Priority | Module | Remaining functionality |
|---|---|---|
| 1 | Pharmacy catalogue | Manufacturer, composition, strength, dosage form, pack size, prescription requirements |
| 2 | Advanced search | Suggestions, brand filters, medicine composition search |
| 3 | Prescription management | Upload, pharmacist verification, approval and rejection |
| 4 | Customer accounts | Tenant email lookup routes to Google, password sign-in or account creation without a sign-in code. Google redirect, saved addresses and profiles implemented. Google consent walkthrough and mobile OTP pending. |
| 5 | Wishlist | Persistent favourites and move to cart |
| 6 | Returns and cancellations | Admin approval, pickup, replacement, refund processing |
| 7 | Payment service | Razorpay, UPI, cards, tenant-specific payment configuration |
| 8 | Shipping | Pincode availability, delivery charges, delivery estimates |
| 9 | Notifications | Email, SMS and order updates |
| 10 | Invoice management | Downloadable invoices and tax breakdown |
| 11 | Promotions | Coupons, campaign management and offers |
| 12 | Analytics | Revenue, sales, customers and product performance |
| 13 | SaaS management | Subscription plans, tenant billing, feature permissions |
| 14 | Production readiness | Load testing, monitoring, backups, recovery and security hardening |











| Priority | Module | Status |
|---|---|---|
| 1 | Pharmacy catalogue | ✅ Core completed |
| 2 | Wishlist and cart | ✅ Core completed |
| 3 | Advanced product search and filtering | Complete locally. Search sync and storefront integrated. Verified both tenants in Chrome, 17 storefront tests passed. Sustained load testing remains under production hardening. |
| 4 | Prescription management | Control Plane 022 applied locally. Provisioning shows tenant requests separately from clearance. Media checks signed tenant clearance. Media 002 applied to both local tenants. Runtime privileges and cross-tenant database denial verified. Document routes disabled. Submission history and tenant admin queue tested with synthetic data. Local sample-only UI available with MEDIA_SAMPLE_TENANT_ID plus a tenant request. Sample decisions reset on Media restart. Media 003 pending local approval. Real handling and checkout remain disabled. |
| 5 | Customer profile and saved addresses | Pending |
| 6 | Returns, cancellations and refunds | COD cancellation, inspection, replacement stock retries and refund requests deployed locally. Admin order history supports date and status filters, newest-first pagination and buyer lookup. RTO with tenant attempt limits, warehouse inspection and stock reconciliation deployed locally. Phase 3 manual COD refunds deployed locally with review, payout claims, receipt references and customer history. Customer browser acceptance and online refunds pending. |
| 7 | Payment service | Pending |
| 8 | Shipping and delivery management | Pending |
| 9 | Invoices and tax management | Pending |
| 10 | Notifications | [Phases 4A through 4C](backend/services/notifications/README.md) installed locally. Tenant inbox, RabbitMQ recovery, customer and admin bells, unread counts, history and read actions. New order, delivery, return, replacement and COD refund events connected locally. Live purchase walkthrough pending. External delivery off. |
| 11 | Promotions and coupons | Pending |
| 12 | Tenant analytics | Pending |
| 13 | SaaS subscriptions and billing | Pending |
| 14 | Production hardening and load testing | Pending |