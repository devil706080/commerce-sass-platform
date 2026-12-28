# Search & Discovery

This first increment is an internal PostgreSQL search index. It is not on the live storefront request path.
The API reads only published records from its own tenant schema. Catalogue remains authoritative.
No price, rating, stock or customer data is stored here. Revalidate publication before displaying hits
and price and availability before purchase. Never serve snapshots directly as purchase authorisation.

## Deployment and trust

Use the existing Compose network (service name search-discovery, internal port 8080).
No host port, registry, or broker implementation is added. Configure SEARCH_DB_HOST,
SEARCH_DB_PORT and SEARCH_DB_SSLMODE through the environment. For external PostgreSQL use
verify-full and supply PGSSLROOTCERT through a mounted CA certificate. The local Compose
defaults are for development. Connection options are centralised in config/settings.py.
Provisioned per-tenant passwords stay in the existing secret volume under PROVISIONED_SECRETS_DIR.
Keep credential files out of images, command arguments and logs.

Control Plane migration 021 registers the search service key. Request a search provisioning
job for each tenant through the existing operator API. The provisioner creates the search
schema and separate search_mg and search_rt roles. Run the Search migration below and
record MIGRATED. Keep smoke_status PENDING until a trusted snapshot has been loaded and
checked against Catalogue. The broker issues search-api tokens only for verified active
storefront hosts with passed readiness checks. Do not reuse Catalogue credentials.
The API requires a signed X-Tenant-Context from the platform-control-plane issuer for
the storefront channel. User-specific authorization can be added in api/dependencies.py.
The tenant token identifies the store only. There is no customer-specific result set.

## HTTP contract

GET /health checks process liveness only.
GET /api/v1/search/products accepts q (2-100 characters, up to 12 words), category slug,
manufacturer, dosage_form, limit (1-50) and cursor. Use a small limit for suggestions.
Matches use simple full-text terms, a final alphabetic prefix, exact SKU and name boosts,
then weighted relevance with product ID as tie-breaker. Filters are exact. No fuzzy substitution.
Return fields are items (product_id, name, manufacturer, dosage_form, pack_size) and next_cursor.
Use the cursor only with unchanged search terms and filters. A revision change returns 409.
Missing or invalid tenant context returns 403, malformed input 422, unavailable index 503.

## Operator jobs

Run from this service directory with the provisioned secret directory and DB settings configured.
The second UUID is the reference filename without the .json suffix, never a password.

    uv run --locked python -m search_discovery.workers.rebuild TENANT_UUID SECRET_UUID migrate
    uv run --locked python -m search_discovery.workers.rebuild TENANT_UUID SECRET_UUID rebuild REVISION COUNT < snapshot.jsonl

Only feed trusted complete exports. Each line is a Catalogue product plus tenant_id and
category slug, validated by ProductRecord. COUNT includes drafts. Revisions are increasing
positive integers for a single tenant. Old or repeated revisions are ignored. An empty
snapshot intentionally removes all documents. The job uses COPY within one transaction.
Readers see a consistent revision. A failed import preserves the old index, which can become stale.
For a synchronized tenant use only a consistent Catalogue snapshot with its exact feed revision.
An arbitrary high revision would skip subsequent changes. Pause workers during manual recovery.

## Incremental synchronization

Apply Catalogue migration 004 and configure a dedicated CATALOGUE_SEARCH_FEED_TOKEN
in Catalogue and the worker. The worker uses CONTROL_PLANE_INTERNAL_URL and
CATALOGUE_API_INTERNAL_URL on the private service network. Keep the broker token and
feed credentials out of client applications. Use TLS outside isolated development.
After provisioning Search and running its migration, bootstrap with trusted job metadata.

    python -m search_discovery.workers.sync --bootstrap HOST TENANT_UUID SEARCH_SECRET_UUID

This reads Catalogue in revision order and compares the complete published projection
against the index with the runtime login. Retry after concurrent catalogue edits if the
verification fails. Only mark Search smoke checks passed after successful verification.
Run the search-worker Compose service for continuous sync. It discovers verified
storefront domains and requests signed contexts from the existing broker. Unready
stores cannot be synchronized by the automatic worker. Bootstrap them first.

Each worker process has SEARCH_WORKERS slots (4 by default). A session advisory lock
prevents overlapping writes for a tenant, including across replicas. Use direct PostgreSQL
connections or session pooling for writers. Each turn reads up to SEARCH_BATCH_PAGES
pages (4 by default) of 250 changes. Removal records delete documents. Successful pages
advance the checkpoint in the same transaction. Errors back off per host with jitter up
to 257 seconds. Idle stores poll every SEARCH_POLL_SECONDS (30 by default). Monitor failed
host logs and compare source and committed revisions for lag. Discovery currently lists
all active storefront hosts per replica. Shard scheduling before large fleet rollout.

API readers reuse connections only for identical tenant and credential references.
SEARCH_READER_LIMIT (12) and SEARCH_TENANT_READER_LIMIT (8) cap simultaneous readers
per process. SEARCH_IDLE_SECONDS (30) expires idle entries at the next checkout.
Exhausted capacity returns 503. Budget all replicas against PostgreSQL capacity.
The local worker uses the existing Search migrator login for writes, as rebuild does.
Provision a dedicated DML-only worker role and isolate secret mounts before production.

## Tests

Run uv run --locked pytest tests -q -s. Integration tests require SEARCH_TEST_CLUSTER
pointing only to a disposable PostgreSQL cluster with database and role creation privileges.
The suite creates random databases and roles. Discard the whole test cluster afterwards.
Set SEARCH_TEST_VOLUME=100000 for a single-client synthetic smoke test, not a throughput benchmark.
