# Implementation tracker

## Storefront cards and local startup

- Storefront serves published product image references through its tenant-scoped Media route.
  Home and catalogue cards share the image component with product detail and render the
  active offer label supplied by Pricing. A missing image uses a neutral icon.
- Local Compose restart policies are enabled for Keycloak, Platform Console and Tenant Admin.
- Deployed the Storefront and verified catalogue responses for both registered local stores.
  The Cart commerce gateway and the checkout and order flow remain pending.

## Storefront image delivery — Media (2026-12-05)

- Implemented `GET /api/v1/store/media/{asset_id}/content`, requiring signed media-api context
  with channel=storefront. Existing admin upload/delete/read routes explicitly require tenant_admin.
- Moved HTTP routes into `media/api/routes.py`; main composes the app. File lookups stay in the
  service and must resolve within the tenant directory. Content responses are inline WebP with
  nosniff and private/no-store caching. Tenant IDs are validated as UUIDs.
- 13 tests passed, scoped Ruff lint/format passed, locked Docker build passed. Recreated Media
  only, retaining the existing storage volume/database. No migration or new credentials.
- Live health and both real tenant runtime database reads passed; missing/forged contexts and
  unauthenticated admin reads were denied. No existing uploaded-image references were exposed by
  the public catalogue, so existing product-image byte verification remains unavailable. Test-file
  delivery and cross-tenant denial passed in isolated tests.
- Next app increment: Storefront image proxy tied to published Catalogue references, reusable
  image/pricing/card components and dynamic offer labels. Cart and Checkout remain separate work.

## Storefront image prerequisite — Control Plane (2026-12-05)

- Approved storefront broker contexts now include `media_fixture` with audience `media-api` and
  channel `storefront`. Existing active-tenant, verified-domain and service-readiness checks remain.
- Tenant resource references remain server-only; no tenant-specific constants, browser credentials,
  new schema or business data were introduced. Identity/Inventory storefront contexts remain denied.
- 48 Control Plane unit/security tests passed; scoped lint/format and strict MyPy passed. Rebuilt
  and recreated only the Control Plane; live checks passed for both existing storefront tenants.
- This completes only the routing prerequisite. Media still requires its storefront read endpoint;
  Storefront card images/redesign, Cart integration and Checkout are not implemented by this change.
- Next increment: Media read-only delivery for signed storefront context, keeping admin mutation
  authorization intact, followed by the separate Storefront image/card increment.

## Pricing runtime-role bug and offer editor fixes (2026-12-04)

- Built and deployed both corrected images; live startup/authentication-denial checks passed.
  No schema migration, privilege expansion or merchant price change was performed.

- Live logs identified stop-offer HTTP 500 from SELECT FOR UPDATE requiring a privilege deliberately
  denied to the runtime role. Removed that row lock; existing product/currency advisory locking
  serializes writes without widening privileges.
- Added atomic offer replacement with history preservation, idempotent retries, stale-edit rejection
  and transaction rollback if replacement validation fails. No new migration is required.
- Tenant Admin now edits offers directly, clears successful offer forms, shows saved regular prices
  outside the edit form, blocks duplicate submissions and explains overlap conflicts. Reduced heavy
  typography and refreshes offer status while the panel is open.
- Database integration fixtures now run repository operations as restricted runtime roles rather
  than owners. This corrects a gap in earlier cancellation verification.

## Product-focused Tenant Admin pricing deployed (2026-12-04)

- Regular prices are created with products; Manage now contains regular-price editing, scheduled
  offers, cancellation and history. Removed the separate Pricing workspace and its unused styles.
- Added short `/api/pricing/...` aliases using a shared server proxy; fixed missing forwarding of
  `Idempotency-Key`, which caused Pricing's required-header 422 response.
- Currency is explicit (no feature default), errors identify invalid fields, and history is paginated.
- Applied Pricing migration 002 to both provisioned tenant schemas through their own Pricing
  migrator roles. Runtime verified SELECT/INSERT and denied UPDATE/DELETE on offer-stop history.
- Built and recreated only Pricing and Tenant Admin. Live Admin/health returned 200; unauthenticated
  short-path requests returned 401; unknown-host requests returned 404. Five frontend tests passed.
- Pending: operator's authenticated visual walkthrough, Storefront custom badge presentation,
  central tenant currency configuration, and production capacity/pooling work.

## Regular prices and scheduled offers — Pricing backend (2026-12-04)

- Implemented regular-price revisions, bounded offers with merchant labels, audited offer stops,
  automatic regular-price fallback and additive offer metadata on price resolution.
- Preserved existing schedules and immutable quote totals. Product/currency resource locks reject
  concurrent overlapping offers and regular-price revisions that invalidate outstanding offers.
- Added migration 002; verified on disposable PostgreSQL only. Application tenant migrations and
  running-container deployment have not been performed.
- Verified 12 tests including real PostgreSQL, API contract and existing tenant-context denial;
  Ruff and strict MyPy passed. No high-traffic capacity claim is made.
- Pending: Tenant Admin product-focused editing and proxy header fix; Storefront badge consumption;
  tenant-owned currency contract; production pooling and load verification.

## Tenant Admin Pricing workspace (2026-12-04)

- Tenant Admin now exposes a tenant-scoped Pricing workspace for MRP, selling price, effective
  start/end dates and immutable schedule history.
- The server-side BFF obtains the `pricing-api` context from the verified Tenant Admin hostname;
  broker tokens and database credentials are never returned to browser code.
- Product onboarding creates a draft first, creates the initial Pricing schedule, prepares
  Inventory and publishes only after those steps succeed. Existing products require an active
  price before the editor allows publication.
- Catalogue's legacy price value is no longer presented as authoritative in Tenant Admin. Product
  cards link to Pricing, while Storefront continues to resolve customer-visible values from the
  Pricing service.
- Coupon/campaign management and tenant-owned currency configuration remain separate increments.

## Dynamic Tenant Admin isolation (2026-11-23)

- Tenant Admin now acts as a server-side gateway. It resolves the browser hostname through the
  Control Plane and sends short-lived, audience-scoped signed context to Identity, Catalogue and
  Media; the browser never chooses a tenant database or receives database credentials.
- Identity resolves the tenant database dynamically and authorizes `(issuer, subject)` against
  that tenant's membership. The exact verified initial-owner email can claim the first owner
  membership once; a Keycloak realm role alone does not grant tenant data access.
- Catalogue and Media no longer contain Lifemac database names, role names, secret filenames or
  tenant-host maps. Their repositories are constructed from request-scoped signed context. Media
  files are also stored below the opaque tenant ID.
- The hardcoded Keycloak `tenant_id` mapper was removed. A separate local synchronizer registers
  exact redirect origins from active verified Tenant Admin domains using an environment-defined
  origin template.
- Runtime verification remains pending because Docker CLI is unavailable to this Codex process.

Platform Control Plane, Phase 1B: **implemented and locally verified**. The Lifemac tenant has passed Catalogue and Inventory migration/smoke readiness and was activated through the authenticated console flow. The local control-plane exit gate is complete; production hardening and additional tenants remain outside this phase.

## Pricing provisioning integration (2026-12-01)

- Control Plane revision `018_pricing_service` is applied and permits `pricing` as a provisionable
  service without storing price schedules or quotes in `platform_control`.
- Pricing infrastructure uses the tenant's opaque database with a dedicated `pricing` schema and
  generated runtime/migrator roles. Secrets remain references to the read-only local secret volume.
- Signed contexts are audience-restricted to `pricing-api`; both Tenant Admin and Storefront
  channels are allowed only for verified active domains with migrated/passed readiness.
- Both active local tenants reached `INFRASTRUCTURE_READY`, then Pricing's own migration ran using
  each generated migrator identity. Runtime smoke checks passed for schema usage/table DML,
  denied schema creation, and denied access to every other existing service schema.
- Both tenant readiness records are `MIGRATED`/`PASSED`. Live contexts resolved to different tenant
  IDs, database names and secret references. Empty-catalogue resolution returned the expected 404.
- The Pricing API is running at loopback-only `127.0.0.1:8060`; Control Plane and Identity sync were
  rebuilt without resetting databases or volumes.

## Initial tenant-owner contact (2026-11-19)

- New tenant creation now requires a validated, normalized initial owner email as onboarding
  metadata. The value participates in idempotency hashing and is returned only through the
  operator-authenticated Control Plane API.
- Existing tenants may receive or correct this value through an audited owner-contact endpoint.
  Audit records contain the operator issuer/subject and action but not the email address.
- Migration `015_owner_contact` adds the nullable column for existing-data safety and restricts
  runtime INSERT/UPDATE to required tenant columns. It is applied and verified as the Alembic head.
- The Platform Console now requires this email during onboarding, displays missing/existing owner
  contacts, and provides an audited editor for existing tenants such as Lifemac.
- Identity & Access is selected by default alongside Catalogue, Inventory and Media during tenant
  provisioning, and its job is labelled correctly in the provisioning dashboard.
- The Control Plane does not create Keycloak users or Identity memberships. The next approval gate
  is Tenant Admin invitation acceptance and membership enforcement.
- The Platform Console now exposes the existing local-domain workflow instead of leaving Domains
  disabled: operators can select a tenant, register a unique `*.localhost` hostname, review its
  persisted status and request deterministic local verification.
- Verification still requires the hostname in `LOCAL_TENANT_LABELS`, and the backend—not the UI—is
  authoritative. Provisioning remains a separate action after owner contact and domain verification.

## Central tenant branding and curated themes (2026-11-18)

- The Control Plane now owns one branding record per tenant, including customer-facing display name, fallback initials, a stable theme key, and a reserved nullable Media logo reference.
- Operators can select one of five curated light themes: Ocean Teal, Emerald, Indigo, Berry, or Amber. There is intentionally no dark/light mode toggle and arbitrary operator-supplied colors are not accepted.
- Tenant creation persists the registry record and its initial branding in the same database transaction. Existing tenants were backfilled; Lifemac Pharma is stored as `LP` with `ocean_teal`.
- Authenticated Control Plane endpoints list the curated themes and read/update a tenant's branding. Updates generate an operator-attributed audit event.
- The Platform Console provides visual theme cards during onboarding and when editing an existing tenant's branding.
- Runtime database writes are column-scoped. The runtime role cannot perform table-wide INSERT/UPDATE and cannot update the reserved `logo_media_id` column.
- This slice does not yet make Tenant Admin or Storefront consume the selected theme. Dynamic frontend application and logo upload remain the next explicitly separate implementation step.

## Identity & Access provisioning boundary (2026-11-18)

- The Control Plane now accepts `identity_access` as a provisionable tenant service and derives an opaque, tenant-scoped `identity` schema with dedicated runtime and migrator roles.
- New tenants can include Identity & Access in their initial provisioning workflow. Existing `ACTIVE` tenants can enable it without being moved backward to `PROVISIONING`.
- The legacy Control Plane service-migration helper is explicitly restricted to its existing Catalogue/Inventory fixtures. It cannot create Identity or Media tables; each owning service must run its own migrations.
- Migration `014_identity_access` is applied. This increment intentionally does not create Keycloak users, invitations or memberships in the Control Plane database.
- The independent Identity & Access service now owns its `identity` migration, verified OIDC
  subject binding, first-owner bootstrap, staff invitations and tenant memberships. Tenant roles
  are enforced from the Identity database rather than trusting a Keycloak realm role alone.
- The service has dedicated runtime/migrator configuration, a tenant-host fail-closed boundary,
  an `identity-api` Keycloak audience and an isolated read-only Identity secret volume.
- Local live migration/API verification remains open because Docker CLI was unavailable to the
  current Codex execution environment. The next approval gate is the separate Tenant Admin UI
  integration after that runtime check passes.

## Increment B: first registry slice in progress

Duplicate-name protection is deployed. The owner-approved migration `002_unique_tenant_name` added a unique index over `lower(btrim(display_name))`. Names differing only by case or outer whitespace are rejected even if they belong to different real businesses; a future approved business-identity policy may be needed. Existing collisions make the migration fail without deleting data.

An environment-configured local browser label preview is deployed and tested. It is not a trusted domain resolver, an authentication mechanism, or a tenant database router.

- API: `POST /api/v1/tenants` creates a pending tenant; GET retrieves/lists with bounded pagination; DELETE requests audited offboarding by transitioning to `DELETION_REQUESTED`. Operator access requires a validated Keycloak token and role; caller-provided tenant/operator headers remain untrusted.
- Owner-approved migrations `001_tenant_registry` through `005_tenant_domains` are applied. Audit events record the authenticated OIDC issuer/subject; no password or token is persisted. Runtime updates remain column-scoped.
- The approved migration was run as `platform_control_migrator`. Runtime gets only the table privileges needed for implemented operations. Worker, provisioner and bootstrap credentials stay out of the HTTP process. No future database permission, role, or schema changes are authorized by this document alone.
- Domain verification, lifecycle transitions, additional configuration and provisioning remain later work; no unauthenticated public tenant operations or placeholder allow-all authentication are acceptable.

## Platform console and operator access: local slice implemented

- A separate Next.js console runs at localhost:3000 and calls only the Control Plane API.
- Local Keycloak provides realm `platform-local`, public client `platform-console`, PKCE S256 and the `platform-operator` role. Direct password grants are disabled.
- The API independently verifies signature, issuer, audience, expiry, subject and role through Keycloak JWKS. UI state or caller headers cannot bypass it.
- Identity secrets are generated into ignored `.env`; the UI does not store them and access tokens remain in Keycloak JS memory.
- The redesigned console includes registry metrics, search/status filters, responsive rows, creation and protected deletion-request dialogs, loading/empty/error/success states, ID copy and explicit future-feature boundaries.
- Tenant lifecycle and operator identity may need new database tables or grants. Each migration must be presented for explicit owner approval before it runs, and executed with the relevant migrator role. Do not use the bootstrap administrator in an application.
- A tenant's browser hostname or local preview label is not proof of identity, authorization, domain verification, or readiness for activation.
- Owner authorized applying necessary schema changes without asking each time until that instruction is changed. Migrations through `005_tenant_domains` were applied using the migrator; future migrations still require review, clear reporting, and least-privilege execution.

## First local tenant onboarding

- `Lifemac Pharma` exists as an opaque tenant record in `PENDING` state.
- `lifemac.localhost` is registered and `VERIFIED` using the deterministic local adapter.
- Local preview resolution requires both `.env` allowlisting and the verified database mapping; unknown hosts return 404.
- Verification does not activate the tenant. Provisioning and activation gates remain next work.

### Remaining identity work

The local provider is not the production identity decision. Production still needs MFA, separate super-admin/support permissions, session revocation and step-up policy, rate limiting, HTTPS/secure cookies or a reviewed BFF session design, monitoring and provider selection. The current broad `platform-operator` role is sufficient only for this local slice. Domain/lifecycle/provisioning work remains incomplete, so the Phase 1B exit gate has not passed.
