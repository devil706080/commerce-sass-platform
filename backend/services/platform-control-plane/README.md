# Platform Control Plane

## Purpose
Own SaaS-level tenant registry and lifecycle, verified domain mappings, plan/entitlement metadata, provisioning orchestration records and database/secret references. This service does not own tenant commerce data.

## Increment A: local foundation

The implementation exposes `GET /health` (process liveness, independent of PostgreSQL) and `GET /ready` (a `SELECT 1` using the runtime identity; 503 on database failure). `/docs` exposes the generated OpenAPI documentation. The tenant registry defines create, list, get and deletion-request operations. Nested domain routes register, list and locally verify tenant hostnames. These routes require a signed OIDC bearer token with the configured issuer, `control-api` audience and `platform-operator` realm role. Missing/invalid authentication returns 401 and missing authorization returns 403.

From the repository root, with Docker Desktop running:

```powershell
python .\scripts\bootstrap_identity.py
docker compose --env-file .env -f .\infra\local\compose.yaml --profile identity --profile platform-control --profile platform-console up -d --build
docker compose --env-file .env -f .\infra\local\compose.yaml --profile identity --profile platform-control --profile platform-console ps
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
```

The API container receives only `PLATFORM_CONTROL_RUNTIME_PASSWORD`; it does not receive the bootstrap, migrator, worker, provisioner, Keycloak administrator or operator passwords. Runtime OIDC configuration consists of issuer, audience and JWKS URL. The migration process separately requires `DB_HOST` and `PLATFORM_CONTROL_MIGRATOR_PASSWORD`. It never uses API credentials.

### Local tenant-domain preview

An authenticated platform operator registers a unique `localhost` or `*.localhost` hostname and
assigns its purpose as `STOREFRONT` or `TENANT_ADMIN`. The local verification adapter can verify
these reserved development names without a DNS provider or environment allowlist. Visit the
application through its hostname (and local development port); `/_local/tenant` resolves a
verified database mapping to its tenant and purpose. Unknown, unverified and deletion-requested
tenants return 404. A browser Host header is still not authorization and must never select a
tenant database by itself. This preview route is disabled in production; production will require
trusted ingress plus a DNS ownership verification adapter.

### Storefront branding and routing contract

`GET /_public/storefront-context` resolves an active tenant through its verified
`STOREFRONT` hostname and returns only customer-safe branding: display name, fallback
initials, selected theme, validated palette and optional logo media identifier. It never
returns tenant database names, roles, secret references or credentials. Unknown,
unverified, inactive and Tenant Admin hostnames return 404.

The trusted Storefront server may request a short-lived routing token using the internal broker
credential. Catalogue uses
`POST /_internal/tenant-context?service_key=catalogue_fixture&channel=storefront`; Cart uses the
same route with `service_key=cart`, Pricing uses `service_key=pricing`, and Media uses
`service_key=media_fixture`. The storefront channel is restricted to explicitly approved
customer-facing services. Identity remains unavailable through this channel. Inventory receives
an `inventory-availability-api` token scoped to read-only availability. Cart
context remains unavailable until Cart has migrated and smoke-checked its own provisioned schema.
Existing Tenant Admin callers use the default `channel=tenant_admin`. Browser code never receives
the broker credential or tenant database routing metadata.

Media contexts are short-lived, audience-scoped (`media-api`) and carry `channel=storefront`.
They require the same active tenant, verified storefront hostname and migrated/smoke-passed
service readiness as all other contexts. This is an internal routing prerequisite, not permission
for a browser to upload/delete/read arbitrary files. The Media service must enforce its separate
storefront read contract; its current admin-only endpoint remains protected. Storefront artwork
must be limited to image references of published products through the Catalogue API. No service
receives another service's credentials, and no raw routing context belongs in browser image URLs.

Identity can synchronize Keycloak redirect origins from the broker-protected
`GET /_internal/storefront-domains`, which returns only verified storefront hostnames belonging to
active tenants. `GET /_internal/tenant-admin-domains` provides the corresponding admin hostnames.
Neither feed contains tenant IDs, database routing metadata or credentials.

To run on the host from this service directory, first securely populate the required environment variables from the ignored root `.env` and set `DB_HOST=127.0.0.1`, then run `uv sync --locked` and `uv run uvicorn platform_control_plane.main:app --host 127.0.0.1 --no-access-log`. Run migrations separately with `uv run alembic upgrade head` using migrator settings only after explicit owner approval. Revision `001_tenant_registry` creates three platform-metadata tables; future revisions belong to this service alone.

Run `uv lock --check`, `uv run ruff check src tests migrations`, `uv run ruff format --check src tests migrations`, `uv run mypy src`, and `uv run pytest`. Integration tests require `RUN_DB_INTEGRATION=1`, a running local database and the runtime settings. Tests must never use the bootstrap administrator in the API.

The source package contains API routes, Pydantic configuration and safe event logging in `core/`, engine and sessions in `database/`, FastAPI dependencies, and response schemas. `main.py` starts and disposes the engine. `migrations/` configures Alembic with the separate migrator. The Dockerfile uses a non-root user and excludes local secrets from its build context. Request IDs are generated by the server, and log events contain no request bodies, credentials, SQL, or exception strings.

Registry behavior: `POST` requires `Idempotency-Key` (1-128 characters), a `display_name`
and a validated `initial_owner_email`; it creates an opaque UUID with status `PENDING`, records
an audit event atomically with the authenticated OIDC issuer/subject, returns 201, returns 200 for
an identical retry, and returns 409 for a reused key with different content. The normalized owner
contact is onboarding metadata for the Identity bootstrap workflow; the Control Plane does not
create credentials or memberships. `PUT /api/v1/tenants/{tenant_id}/owner-contact` supports an
audited correction for existing tenants without recording the email in audit-event text. GET list
uses `limit` (1-100, default 20) and `offset` (0-10000); GET by ID returns 404 if absent. DELETE
performs an idempotent, audited transition to `DELETION_REQUESTED`; it never erases tenant
databases or bypasses retention/offboarding review.

Local domain behavior: `POST /api/v1/tenants/{tenant_id}/domains` registers a normalized globally
unique `localhost` or `*.localhost` hostname in `PENDING_VERIFICATION`, with one `STOREFRONT` and
one `TENANT_ADMIN` hostname permitted per tenant. The local verify endpoint changes the reserved
hostname to `VERIFIED` without public DNS. Pending, provisioning, failed and active tenants may
manage domains; deletion-requested tenants fail closed. Provisioning specifically requires the
verified Storefront domain. Production public domains and provider verification remain separate.

Limitations: local Keycloak uses development mode and one broad operator role. Production MFA, granular super-admin/support permissions, session revocation policy, rate limiting, TLS and reviewed identity-provider configuration are not implemented. Domain verification, lifecycle transitions and provisioning remain later Phase 1B increments. Each owned table is explicitly restricted, and Alembic revokes runtime access to its version table after online migrations. Local passwords are ignored environment values and production requires a reviewed secret provider. Image tags are version-pinned but not digest-pinned. The service is not approved for production.

## Data ownership
Singleton `platform_control` database only. Never store tenant products, customer profiles, carts, inventory, orders, payment transactions or provider secrets in plaintext here. Store opaque secret references only.

## Process boundaries
- HTTP API: tenant registry/domain/lifecycle operations, least-privilege `platform_control_runtime` DB role.
- Migration runner: this service's Alembic migrations, `platform_control_migrator` role.
- Provisioning worker: reads/writes only authorized provisioning-job rows using `platform_control_worker`; database/role creation uses a separate privileged credential supplied only to that isolated worker. No public route can call arbitrary SQL/provisioning commands.
- The worker creates one tenant database, service schemas, roles and secret references. It MUST NOT run Catalogue/Inventory/Orders or any other owning-service migrations. Each owning service runs its own schema migration job using its own migrator.

## First implementation increments
1. Health/readiness and validated configuration.
2. Control-plane schema and migrations.
3. Tenant registry with lifecycle state machine and audit metadata.
4. Domain registration/verification state using a deterministic local test adapter only.
5. Durable provisioning job state and worker boundary.
6. Two-tenant provisioning proof and negative credential tests.

## Identity & Access infrastructure boundary

The Control Plane can provision the `identity_access` service boundary for a tenant. It creates
only the opaque tenant database metadata, dedicated `identity` schema, runtime/migrator roles and
local secret reference. It does not create Keycloak users, invitations, staff memberships or
Identity tables, and it never runs Identity migrations. Active tenants may enable this additional
service without regressing their lifecycle status; new tenants continue through `PROVISIONING`.
It stores the initial owner contact needed to request the first Identity invitation, but it never
stores an owner password, Keycloak credential or tenant membership.

## Cart infrastructure boundary

The Control Plane recognizes `cart` as a provisionable tenant service and creates only its opaque
tenant-database metadata, dedicated schema/roles and secret reference. Its signed tenant context is
audience-restricted to `cart-api`. Cart owns the tables and migration process; the Control Plane
does not embed Cart SQL or mark Cart ready before the owning service reports successful migration
and smoke validation.

## Pricing infrastructure boundary

The Control Plane recognizes `pricing` as a provisionable tenant service and creates only its
opaque tenant-database metadata, dedicated `pricing` schema, runtime/migrator roles and local
secret reference. Signed contexts are restricted to the `pricing-api` audience and are available
through Tenant Admin and Storefront channels only after Pricing reports migration and smoke
readiness. Pricing owns its tables, migrations, price schedules and immutable quotes; none of
those records are stored in `platform_control`.

## Security invariants
- Tenant context derived from trusted ingress + verified domain lookup.
- Browser-supplied tenant IDs are never database-routing authority.
- Verify signed internal context issuer, audience, expiry, key ID/signature and tenant lifecycle.
- Tenant DB access denied by default; revoke `CONNECT`/`TEMPORARY` from `PUBLIC`.
- Runtime role cannot create databases/roles or apply DDL. Provisioner credential is never loaded by the HTTP API.
- Provisioning is idempotent, bounded, auditable and recoverable.

## Required tests
See `docs/agent-prompts/PHASE_1B_PLATFORM_CONTROL_PLANE.md` for full entry, exit, failure-injection and tenant-isolation criteria.

### Prescription preferences

Apply Alembic 022 before deploying the updated broker. Operators can read and update
`/api/v1/tenants/{tenant_id}/prescriptions` with GET and PUT. Send `requested` and
the last read `revision`. Refresh on conflict. Changes are audited. Both flags default
to false. The runtime role cannot grant clearance. There is no clearance workflow yet.
The signed Media, Catalogue and Checkout contexts carry the effective preference for
active tenants. It grants no document access or permission to sell restricted items.

Only the Media context additionally receives `prescription_requested` for the
local sample exercise. This flag is never proof of clearance.
