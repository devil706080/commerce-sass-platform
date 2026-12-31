# Notifications | Phases 4A through 4C

This service owns a durable in-app inbox in each enabled tenant database.
The API stores one event per recipient. A delivered row means available in
the inbox. It does not mean read, emailed or received by a mobile device.
See [intake contract](../../contracts/events/notification-intake-v1.md).
Phase 4B adds private inbox access under /api/v1/inbox/{channel}. The signed channel must match storefront or tenant_admin.
A bearer token and a separate Identity context are mandatory. Active membership
determines the recipient. Browser-provided recipient identifiers have no effect.

GET returns ten delivered items by default with a recipient-scoped cursor and
unread count. GET /unread returns the count only. POST /read?event_id=UUID
and POST /read-all mark delivered entries as read. A foreign, unknown or
undelivered item returns 404. Both apps use the shared notification bell. Signed-in users see five recent
notifications, then ten per history page. The bell checks every 8 to 10 seconds while visible, with backoff on failures.
It updates recent entries in place while open and preserves older history pages.
Guests do not poll. A rising unread count prompts each visible order page to
reload its authorised data. Tab return and a one-minute fallback cover missed updates.
The storefront uses the customer_id returned by Identity through Notifications.
The browser supplies neither the tenant nor recipient ID. Tenant Admin uses the
staff principal ID and requires an active owner or admin membership.

## Orders relay

Apply Orders migration 010 in each tenant before upgrading Orders. Existing events and
pending checkouts stay outside the relay. New confirmations, cancellations, delivery
changes, returns, replacements and COD refund updates share the order transaction.
The relay resolves active customer and staff memberships per tenant at dispatch time.
Packed, out-for-delivery and delivered updates go only to the buyer. The staff
inbox also excludes earlier copies from history and unread counts. Opening a staff
alert fetches the exact order through the authorised admin order filter.

An open bell resolves up to ten event IDs in a single Orders lookup per page.
Storefront uses Checkout to enforce membership and customer ownership. Orders reads
the original product names, matching returns and refunds to their purchased line.
No product names are stored in the notification or broker. If lookup fails, the
bell still shows the status and a link to the order.
Inactive recipients are skipped. The inbox sorts delivered updates by event time.

The relay claims up to 50 events per tenant with a 90-second lease. Delivery happens
outside the transaction. Lost acknowledgements reuse the original event ID. After 20
failed attempts the source row retains notification_failed_at for investigation.
Check the affected tenant's orders.outbox before replaying a failed event. For an
already accepted message use the separate Notifications worker replay below.

```powershell
docker @dc exec orders-notification-relay /app/.venv/bin/python -m orders.workers.notifications --replay HOST TENANT_UUID EVENT_UUID
```

## Local operation

1. Apply Control Plane 023 and request notifications provisioning for each enabled
   tenant. Use the registered secret UUID and tenant UUID with the Notifications
   migrator. The schema is notifications. Mark readiness MIGRATED and PASSED
   only after the runner verifies runtime access.
2. Generate separate random secrets of at least 32 characters for
   NOTIFICATIONS_LOOKUP_TOKEN, NOTIFICATIONS_ORDERS_TOKEN and NOTIFICATIONS_MQ_PASSWORD in the ignored .env.
   Configure a dedicated RabbitMQ user with access only to the notifications vhost.
   The worker uses the existing Control Plane discovery and read-only secret volume.
3. Run these commands at repository root. Replace the UUID placeholders before use.

```powershell
$dc = @("compose", "--env-file", ".env", "-f", "infra/local/compose.yaml", "--profile", "*")
docker @dc build notifications notifications-worker identity-access orders orders-notification-relay
docker @dc run --rm --no-deps notifications /app/.venv/bin/python -m notifications.migrations.runner TENANT_UUID SECRET_UUID
docker @dc up -d rabbitmq notifications notifications-worker identity-access orders orders-notification-relay
docker @dc logs --tail 30 notifications-worker
```

The existing Control Plane and PostgreSQL services must be running. Configure
NOTIFICATIONS_DB_HOST, NOTIFICATIONS_DB_PORT and NOTIFICATIONS_DB_SSLMODE
for the PostgreSQL endpoint. Credentials come from the provisioned tenant
secret. For external deployments require verified transport, a production
secret store, a private broker network and redundant broker nodes. The local
single broker can restart but cannot provide node failover.

## Failure and capacity controls

PostgreSQL is authoritative. Each publisher walks verified storefront hosts
in rounds, leasing at most one batch per host per round. A transaction lock
bounds in-flight work to four batches per tenant across replicas. Claims
use SKIP LOCKED. Consumers prefetch one batch each and acknowledge after commit.
A broker failure releases the lease. An interrupted worker leaves an expiring
lease. Duplicate or stale references cannot deliver twice.

The default worker has two consumers, 100 records per batch, a 120 second
lease and a 10 second idle poll. Use NOTIFICATIONS_WORKERS,
NOTIFICATIONS_BATCH_SIZE, NOTIFICATIONS_LEASE_SECONDS and NOTIFICATIONS_POLL_SECONDS
to tune these values. Keep the sum of concurrent writers and workers within
the provisioned connection budget. Measure tenant discovery latency and
database connection churn before scaling replicas. Every publisher currently
discovers all active storefront hosts.

Failures back off exponentially with jitter. Inspect notifications.attempts
for batch outcomes and notifications.messages for expired leases, pending age
and dead_at. A failed job reference goes to notifications.inapp.v1.dead.
The durable record is parked after NOTIFICATIONS_MAX_ATTEMPTS (default five).
Investigate the cause before replay. Only an operator with worker access can run
the following command. It rechecks the verified hostname and resets one exhausted
record. It cannot replay an already delivered record.

```powershell
docker @dc exec notifications-worker /app/.venv/bin/python -m notifications.workers.replay HOST TENANT_UUID EVENT_UUID RECIPIENT_UUID AUDIENCE
```

## Verification

Use disposable PostgreSQL and RabbitMQ instances only. Set NOTIFICATIONS_TEST_DSN
to a disposable PostgreSQL administrator DSN, NOTIFICATIONS_DB_HOST and
NOTIFICATIONS_DB_SSLMODE to that instance, and NOTIFICATIONS_MQ_HOST,
NOTIFICATIONS_MQ_USER, NOTIFICATIONS_MQ_PASSWORD and NOTIFICATIONS_MQ_VHOST to
the test broker. For local plain AMQP set NOTIFICATIONS_MQ_TLS=false.
Run `uv run --locked pytest -q`. The suite creates opaque test roles and databases
and exercises real broker redelivery. Destroy the disposable instances afterward.
