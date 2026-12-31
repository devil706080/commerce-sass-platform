# Identity & Access

**Status:** Dynamic tenant staff identity boundary and verified-domain Keycloak client
synchronization implemented. Container/runtime verification is required after rebuilding the
local stack.

## Implemented scope

This service owns tenant-scoped staff principals, invitations and memberships. Keycloak performs
local OIDC authentication; this service remains the source of truth for tenant membership and
staff role authorization. A Keycloak realm role alone does not grant access to tenant data.

Implemented endpoints:

- `POST /api/v1/staff/invitations` creates an idempotent seven-day invitation.
- `POST /api/v1/staff/invitations/accept` binds the verified OIDC issuer/subject to the invited
  email and activates the tenant membership.
- `GET /api/v1/me` returns the caller's active membership.
- `GET /api/v1/staff` lists tenant staff for an owner or administrator.
- `GET /health` reports process liveness without exposing tenant or credential information.

Roles are `TENANT_OWNER`, `TENANT_ADMIN`, `CATALOGUE_MANAGER`, `ORDER_MANAGER` and `VIEWER`.
Platform operators may only create the first owner invitation. After owner bootstrap, tenant
owners/admins manage staff; only an owner may invite another owner.

## Security and tenant boundary

- The Tenant Admin server sends a short-lived Control Plane-signed context created from a verified,
  active Tenant Admin hostname. Identity validates its issuer, audience, signature and expiry.
- The browser cannot select a tenant, database, role or secret reference using a header, query
  parameter or request body.
- Bearer tokens must be RS256 tokens with the configured issuer, `identity-api` audience,
  expiration, subject, email and `email_verified=true`.
- Principal identity is `(issuer, subject)`; matching email alone never links accounts.
- The runtime role has table DML only. The independent migrator role owns schema changes.
- Database passwords are resolved from the signed secret reference in the local read-only secret
  volume and never enter a token, browser response, image or committed Compose configuration.
- The exact verified initial-owner email may claim the first owner membership once. After that,
  access always requires the tenant database membership bound to `(issuer, subject)`.

## Local configuration

The Control Plane must provision and migrate `identity_access` for each tenant. Runtime tenant
routing is automatic; configure only shared infrastructure/OIDC settings and generated secrets:

```text
TENANT_CONTEXT_BROKER_TOKEN
TENANT_CONTEXT_SIGNING_SECRET
IDENTITY_OIDC_ISSUER
IDENTITY_OIDC_AUDIENCE
IDENTITY_OIDC_JWKS_URL
```

The local Keycloak synchronizer reads active verified Tenant Admin and Storefront hostnames from
protected Control Plane endpoints. It updates the independently configured `tenant-admin` and
`storefront` clients with exact redirect origins and removes the obsolete hardcoded `tenant_id`
mapper. Client IDs, audiences, ports and origin templates are deployment configuration; no tenant
hostname or ID is committed to Identity code or the realm configuration.

The Storefront client receives only its configured API audiences. Local defaults include
`identity-api` and `cart-api`; production must review this list and use HTTPS origin templates.
Unknown, unverified and inactive tenant domains never enter the Keycloak allowlist. A malformed or
unavailable Control Plane response fails closed and leaves the last valid Keycloak configuration
in place.

```powershell
docker compose --env-file .env -f .\infra\local\compose.yaml --profile identity --profile platform-control --profile identity-access up -d --build keycloak platform-control identity-access identity-config-sync
```

Do not use the PostgreSQL bootstrap administrator, provisioner or Control Plane credentials for
this service.

## Development checks

From this directory:

```powershell
uv sync --locked --group dev
uv run --group dev ruff check src tests
uv run --group dev mypy src
uv run --group dev pytest -q
```

## Deliberately pending

This increment does not implement customer password/OTP/social login, server-managed browser
sessions, MFA, recovery, session revocation, invitation email delivery, staff role/status mutation
or audit-event publication. Those require separately approved Identity increments and provider
decisions. Tenant Admin consumes these APIs only through its server gateway and never writes
Identity tables directly.

## Tenant customer memberships

Apply Identity migration 002 to each tenant with the Identity migrator before
enabling customer login. The Identity service owns identity.customer_memberships.
New tenant onboarding must run the Identity migration runner through version 002.

A Keycloak account must have a verified email and the customer realm role.
A tenant owner or admin registers its Keycloak user ID and email in Tenant Admin
under Customers. Membership is keyed by the verified token's issuer and subject
inside that tenant's database. Register the account independently in each store
where it should have access. Passwords stay in Keycloak.

Storefront pages require fresh interactive sign-in and validate tenant membership
before showing the customer as signed in. Cart and Checkout verify the membership
server-side on every authenticated request. Guest browsing and guest carts remain
available. Keycloak still shares a realm across storefronts.

Local rollout verified: Identity migration 002 is applied to Lifemac and LLP.
With one Keycloak test identity, the live storefront membership API returned 200
on Lifemac, 403 on LLP before enrollment, and 200 on LLP after independent
enrollment. Temporary verification records were removed.

## Customer profile and address book

Run the Identity migration runner with each tenant's provisioned migrator settings
through version 003 before enabling customer profiles. Each tenant database assigns
a unique customer ID to each membership. The current login email remains read-only.
The contact phone is optional and is not a verified sign-in credential.

The storefront forwards authenticated requests to these Identity routes with a
server-issued storefront tenant context. The customer role and active membership
are required. The browser cannot select the customer ID.

- GET or PUT `/api/v1/customers/me/profile` reads the address book or updates contact details.
- POST `/api/v1/customers/me/addresses` adds a saved delivery address.
- PUT or DELETE `/api/v1/customers/me/addresses/{id}` edits or removes an owned address.

The first address is the default. Selecting another default replaces it. Removing
the default promotes the oldest remaining address. Checkout copies the chosen
address into the order flow. Changes to saved addresses do not rewrite past orders.

Tenant admins and owners can resolve up to 50 customer subjects per order
page via POST /api/v1/customers/lookup. The tenant database and staff issuer
scope this lookup. The response contains only subject, display name and email.

## Google customer sign-in

Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and GOOGLE_SIGN_IN_ENABLED=true
in the ignored local environment. Only identity-config-sync receives the Google
credentials. It configures the provider on startup. Recreate it on rotation.
Register the exact Keycloak broker callback in the Google web client.
Rebuild storefront when changing the public enablement flag.

POST /api/v1/customers/me accepts enabled, verified Google or local email sessions issued for the
storefront client with the customer role. The subject comes from the signed token.
The signed storefront context selects the tenant database. First registration
creates a customer profile without reviving revoked memberships or linking by
email. GET remains read-only. The default Keycloak first broker login flow handles
existing-account ownership checks. To disable the broker itself, disable the
provider in Keycloak as well as switching off the application feature.

## Storefront sign-in

Local customer registration uses Google when enabled. Existing customers
can still sign in with a password. Password self-registration is off by
default. Enable EMAIL_SIGNUP_ENABLED only with working SMTP configured
in Keycloak. This enables realm-wide registration and email verification.

Apply Identity migration 004 per tenant before enabling email discovery.
Existing memberships default to password sign-in. For existing Google links,
reconcile the provider against the Keycloak issuer and subject in each tenant.
Never link identities by email alone. The same-origin storefront
submits the address under signed tenant context. Identity returns the sign-in
method for active memberships or a creation prompt for unknown addresses.
This deliberately reveals account presence and provider before authentication.
Redis limits lookups per browser and store (SIGN_IN_LOOKUPS_PER_MINUTE).
Apply per-source limits at the trusted ingress before public rollout. Browser
cookies can be discarded. Discovery never creates a membership or session.

Google-linked customers continue to Google. Password customers use the
customer sign-in theme. New users can create an account with Google when
enabled. Revoked memberships stay revoked.
