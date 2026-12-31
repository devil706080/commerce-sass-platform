# Notification intake v1

An internal producer relays an immutable event after committing its own outbox.
POST /_internal/v1/events with the Orders bearer token and X-Tenant-Context
issued for notifications-api, channel storefront, from the verified hostname.
No browser route is exposed. Orders remains responsible for obtaining authorized
recipient IDs from its own trusted workflow. Orders resolves active recipients through Identity. Intake accepts a single Event or a batch of 1 to 100 events for one tenant. A conflict rolls back the batch.

The exact JSON contract is Event in backend/services/notifications/src/notifications/domain.py.

| Field | Meaning |
| --- | --- |
| event_id | Stable source outbox UUID reused on every retry |
| tenant_id | Tenant UUID matching the signed context |
| aggregate_id | Order UUID |
| event_type | Versioned order, return, replacement and refund events listed in Event |
| occurred_at | Original event time with UTC offset |
| correlation_id, causation_id | Workflow and triggering event UUIDs |
| audience | customer or staff |
| recipient_id | Stable tenant customer UUID or staff principal UUID |

No rendered text, personal contact information, prescription or payment data is accepted.
202 confirms durable intake. Identical retries return duplicate=true. A changed payload
for the same tenant, event, audience and recipient yields 409. Investigate conflicts
and invalid payloads. Renew expired context and retry transient failures with backoff.
Never mark the source outbox published on a timeout or error.

Packed, out-for-delivery and delivered events are customer-only. Staff history excludes these updates.

Internal RabbitMQ jobs carry only tenant_id, hostname and a random lease UUID.
The worker resolves a fresh context before accessing any tenant database.
