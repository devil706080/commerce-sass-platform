# Media

**Status:** Tenant-scoped image upload runtime implemented for Tenant Admin. JPEG, PNG and WebP
content is validated, decoded, pixel-limited and re-encoded to WebP before storage. Metadata and
files are routed from a short-lived signed tenant context; browser-selected tenant IDs are denied.

## Bounded context and data ownership

Tenant media metadata, upload authorization and asset references. One media metadata database per tenant.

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
No schema migration or new credentials are required. Storefront card/image integration remains
the next independent app increment; this endpoint alone does not alter customer pages.

Tests run with `uv sync --locked --group dev` then `uv run pytest tests -q`. The tests use
temporary decoded WebP files and tenant-scoped repository doubles; live verification additionally
uses existing service runtime roles through the deployed APIs without modifying business data.

## Required independent structure when this service is approved

```text
media/
├── README.md
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── migrations/
src/media/         Service package
    api/           HTTP routes and request dependencies
    config/        Runtime settings
    core/          JWT verification and authorization
    repositories/  PostgreSQL access
    services/      Application workflows
    main.py        FastAPI startup
tests/             Service and security tests
```

## Rules

- This service owns its database schema, migrations, repositories, database credentials and runtime package.
- Provision one dedicated logical database for each tenant served by this service.
- Do not query another service's database or import its domain/ORM/repository code.
- Use versioned HTTP APIs or versioned events for cross-service communication.
- Enforce trusted tenant context, authorization, idempotency and safe logs.
- Add service-specific unit, integration, contract, security and tenant-isolation tests.
- Do not scaffold or implement until its phase/task is explicitly approved.

## Dependencies and contracts

To be defined and approved in Phase 0 ADRs and API/event contracts. Do not guess upstream/downstream dependencies.
