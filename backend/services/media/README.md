# Media

**Status:** Tenant-scoped image upload runtime implemented for Tenant Admin. JPEG, PNG and WebP
content is validated, decoded, pixel-limited and re-encoded to WebP before storage. Metadata and
files are routed from a short-lived signed tenant context; browser-selected tenant IDs are denied.

## Bounded context and data ownership

Tenant media metadata, upload authorization and asset references. Media owns its schema within each tenant database.

## Initial capability scope

Safe uploads, MIME/content validation, tenant-scoped file references and lifecycle.

## Storefront read contract (2026-12-05)

`GET /api/v1/store/media/{asset_id}/content` returns an existing tenant-owned WebP image.
The caller must provide a short-lived Control Plane `media-api` context with
`channel=storefront` in `X-Tenant-Context`. This is a server-to-server route: the Storefront BFF
must first verify that the asset is referenced by a published product through Catalogue. Media
owns asset existence/storage, not product publication, and never queries Catalogue's database.
Do not expose internal context tokens, resource references or database credentials to browsers.

The response contains only image bytes, with inline disposition, `nosniff` and `private, no-store`.
Missing context returns 404; invalid/expired context returns 401; wrong channel returns 403;
unknown/cross-tenant/missing-file assets return 404. An asset UUID or browser tenant header alone
never selects a tenant. File resolution must stay inside that tenant's storage directory.

Existing admin upload, deletion and content endpoints require staff identity AND
`channel=tenant_admin`; a storefront context cannot authorize them. Main only composes the app;
HTTP routes/dependencies live in `api/routes.py`, with upload and file lookup in `MediaService`.
No schema migration or new credentials are required. Product galleries use this endpoint through the storefront server.

Tests run with `uv sync --locked --group dev` then `uv run pytest tests -q`. The tests use
temporary decoded WebP files and tenant-scoped repository doubles; live verification additionally
uses existing service runtime roles through the deployed APIs without modifying business data.

## Local sample exercise

For a single local tenant, set MEDIA_SAMPLE_TENANT_ID in the local environment
to the tenant UUID and leave MEDIA_PRIVATE_DOCUMENTS_ENABLED=false.
Recreate Media and request access for the tenant in Provisioning. The signed
Media context must contain prescription_requested=true on a verified
*.localhost hostname. This does not set real clearance. The two modes are
mutually exclusive. Sample mode has no file routes, migration dependency or
checkout effects. The empty POST to /api/v1/customers/me/documents/submissions/sample
uses a UUID idempotency key. Only active tenant admins and owners can decide
on the synthetic queue. It holds up to 500 items in one local process and
resets when Media restarts. Removing the environment setting and recreating
Media disables the exercise.

## Private customer documents (disabled by default)

This is a storage boundary for synthetic testing. It does not implement pharmacist
review, regulatory eligibility, retention rules, or purchase authorization.
Keep MEDIA_PRIVATE_DOCUMENTS_ENABLED=false for live tenant data until those
requirements and private storage controls are approved and verified.

Upload, read and delete require the signed storefront media-api context to contain
the JSON boolean `prescription_management: true` and a matching Identity membership.
Missing or incorrect entitlement returns 404 before contacting Identity. After
withdrawal, previously issued contexts can remain valid for up to 60 seconds.
Product image routes do not depend on this setting.

For a disposable provisioned test tenant, run the Media-owned migration with the
tenant UUID and Media secret reference UUID (without the .json suffix).

    python -m media.migrations.documents TENANT_UUID MEDIA_SECRET_UUID

The runner applies Media 002 and 003. It creates private_documents in the provisioned Media schema. Public
product images continue to use assets. Private files reside in a separate private
subdirectory under the tenant storage root. The product route accepts only the
canonical file name derived from the product asset ID. No original filename or
document URL is persisted for private uploads.

Only POST /api/v1/customers/me/documents/submissions explicitly submits a new
image for review. GET on the same route lists the owner's status history.
GET /api/v1/admin/prescriptions lists pending items, GET /{id}/content previews
one pending image and PUT /{id}/APPROVED or /{id}/REJECTED records one final
decision with membership ID and time. Both lists use page numbers starting at 1.
Staff require matching tenant_admin contexts for media-api and identity-api,
and active TENANT_ADMIN membership from Identity. Review decisions have no
checkout effect. Submitted files cannot be deleted through the generic route.

For synthetic tests, configure IDENTITY_API_INTERNAL_URL, MEDIA_OIDC_ISSUER and the
existing internal signing and database settings. Only enable the routes after
migration. The trusted storefront server must obtain two signed contexts for the
same verified hostname and tenant. Pass the media-api context in X-Tenant-Context,
identity-storefront-api in X-Identity-Context and the customer's Identity bearer
token in Authorization. The Identity customers/me endpoint verifies the customer.
MEDIA_OIDC_ISSUER must match the Identity issuer. Never expose contexts to browsers.

- POST /api/v1/customers/me/documents accepts raw JPEG, PNG or WebP bytes with an
  Idempotency-Key UUID per logical upload. A repeated key returns the first ID.
- GET /api/v1/customers/me/documents/{id}/content returns only the owner's WebP.
- DELETE /api/v1/customers/me/documents/{id} removes the owner record and file.

Exclude credentials, bodies and document IDs from ingress logs. Local storage
is for testing only. File operations and PostgreSQL do not share a transaction.
Recovery from process interruption, storage encryption, lifecycle enforcement,
access auditing and approved reviewer scope are outstanding before real use.

Run python -m pytest tests -q with MEDIA_TEST_DATABASE_URL pointing only to an
isolated disposable cluster with database and role creation privileges.

## Rules

- This service owns its database schema, migrations, repositories, database credentials and runtime package.
- Use the provisioned tenant database and service-specific schema and roles.
- Do not query another service's database or import its domain/ORM/repository code.
- Use versioned HTTP APIs or versioned events for cross-service communication.
- Enforce trusted tenant context, authorization, idempotency and safe logs.
- Add service-specific unit, integration, contract, security and tenant-isolation tests.
- Do not scaffold or implement until its phase/task is explicitly approved.

## Dependencies and contracts

To be defined and approved in Phase 0 ADRs and API/event contracts. Do not guess upstream/downstream dependencies.
