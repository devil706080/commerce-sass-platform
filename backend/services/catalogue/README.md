# Catalogue

**Status:** Catalogue backend increment implemented: tenant-admin JWT authorization, product/category CRUD, product-category assignments, image metadata CRUD, variant CRUD, and product price-rule CRUD in tenant-isolated `catfx` storage. Public category reads expose only categories with at least one assigned published product; category filtering uses the category slug; published product image metadata is publicly readable. Runtime DDL is owned by the service migration job; API startup does not mutate schema.

## Search change feed v1

Configure CATALOGUE_SEARCH_FEED_TOKEN with a dedicated random service secret of at
least 32 characters. Missing or short secrets disable access. Keep this credential
out of browser applications. Use private networking and TLS outside local development.
After Catalogue 003, run for each enabled tenant with the Catalogue secret reference
UUID (the filename without .json) supplied by trusted provisioning metadata.

    python -m catalogue.migrations.search_feed TENANT_UUID SECRET_UUID

Migration 004 takes a write lock for initial seeding. Schedule large backfills
accordingly. Reapplying preserves existing revisions. The Catalogue migrator owns
the trigger and tables. Runtime reads the feed and cannot edit its revisions directly.

GET /_internal/v1/search/changes?after=0&limit=100 requires both the indexer
Bearer token and X-Tenant-Context issued for Catalogue on the storefront channel.
Use 1 to 250 records per page. The response has tenant_id, changes, next_revision
and has_more. Each change has revision, product_id and product (Search ProductRecord,
or null to remove the document). The outbox retains only the latest state per ID,
including tombstones. It is for index convergence, not a historical audit log.

Begin with an empty index at revision zero. Verify the response tenant and product
IDs against the job. Apply changes and persist next_revision atomically in Search,
scoped to that tenant. Ignore replayed revisions, retry failed pages from the last
committed cursor with bounded backoff, and poll again even after has_more is false.
Concurrent edits can move entries to later pages. Never share cursors across tenants.
Rebuild with a fresh index after restoring a database to an earlier revision.

Writes serialize revision allocation within each tenant. Monitor lock waits, backlog
and tombstone growth. Do not purge tombstones without a consumer checkpoint policy.
Set CATALOGUE_TEST_DATABASE_URL only for disposable PostgreSQL and optionally set
CATALOGUE_TEST_VOLUME=100000 to exercise bulk inserts and deep pagination.

## Current API boundary

- Tenant-admin JWT routes manage products, categories, image metadata, variants and current catalogue price rules.
- Swagger/OpenAPI declares HTTP Bearer JWT authentication, so local staff can use the **Authorize** control with a valid Keycloak access token.
- Public storefront routes expose only published products, qualifying categories and image metadata for published products.
- Public storefront routes require a short-lived, signed `catalogue-api` tenant context with `channel=storefront`. The trusted Storefront server obtains that context from the Control Plane using the verified request hostname; browsers cannot select a tenant database with a tenant ID, hostname header or query parameter.
- Image records hold only externally hosted `http`/`https` URLs, alt text and ordering. Upload, malware scanning, transformations and object storage are **not** implemented here; those belong to the future Media service.
- Catalogue price rules are the current local catalogue capability. Checkout pricing must later be calculated by the dedicated Pricing service; a browser must never calculate the final charge.

## Bounded context and data ownership

Tenant-owned products, categories, variants, product attributes and product content. One catalogue database per tenant.

## Initial capability scope

Product CRUD, publication state, variants, attributes and storefront catalogue APIs.

## Required independent structure when this service is approved

```text
catalogue/
├── README.md
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── migrations/
src/catalogue/         Service package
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
- Admin and Storefront contexts are deliberately non-interchangeable. Admin routes accept only `channel=tenant_admin`; public read routes accept only `channel=storefront`. Each valid context creates request-local Catalogue database settings from the signed database, schema, runtime-role and secret-reference claims.
- Add service-specific unit, integration, contract, security and tenant-isolation tests.
- Do not scaffold or implement until its phase/task is explicitly approved.

## Dependencies and contracts

To be defined and approved in Phase 0 ADRs and API/event contracts. Do not guess upstream/downstream dependencies.

## Category icons

For each existing tenant, run the following with the Catalogue migration image
before rolling out the API. Use the provisioned Catalogue secret reference UUID.

    python -m catalogue.migrations.search_feed TENANT_UUID SECRET_UUID --category-icons

New tenant tables include icon_key. Omitting it on PATCH preserves the current
selection. Sending null restores the automatic illustration.
