from uuid import uuid4

from notifications.domain import Event

ACTIVE = "delivered_at IS NULL AND dead_at IS NULL"


class Conflict(Exception):
    pass


def enqueue(db, event: Event):
    values = event.model_dump(exclude={"tenant_id"})
    created = db.execute(
        """
        INSERT INTO notifications.messages(event_id,event_type,occurred_at,aggregate_id,
          correlation_id,causation_id,audience,recipient_id)
        VALUES (%(event_id)s,%(event_type)s,%(occurred_at)s,%(aggregate_id)s,
          %(correlation_id)s,%(causation_id)s,%(audience)s,%(recipient_id)s)
        ON CONFLICT DO NOTHING
        """,
        values,
    ).rowcount
    if not created:
        stored = db.execute(
            """
            SELECT event_id,event_type,occurred_at,aggregate_id,correlation_id,causation_id,
                   audience,recipient_id FROM notifications.messages
            WHERE event_id=%(event_id)s AND recipient_id=%(recipient_id)s AND audience=%(audience)s
            """,
            values,
        ).fetchone()
        if stored != values:
            raise Conflict
    return bool(created)


def claim(db, limit, lease_seconds):
    lease = uuid4()
    changed = db.execute(
        f"""
        WITH due AS (
            SELECT event_id,recipient_id,audience FROM notifications.messages
            WHERE {ACTIVE} AND lease IS NULL AND available_at<=now()
            ORDER BY available_at,created_at LIMIT %s FOR UPDATE SKIP LOCKED
        )
        UPDATE notifications.messages m SET lease=%s,available_at=now()+%s*interval '1 second'
        FROM due WHERE (m.event_id,m.recipient_id,m.audience)=(due.event_id,due.recipient_id,due.audience)
        """,
        (limit, lease, lease_seconds),
    ).rowcount
    return lease if changed else None


def capacity(db, limit):
    # Keep one tenant from filling the shared queue while consumers are slow.
    locked = db.execute(
        "SELECT pg_try_advisory_xact_lock(hashtext('notifications.dispatch')) AS acquired"
    ).fetchone()
    if not locked["acquired"]:
        return False
    return not db.execute(
        "SELECT 1 FROM notifications.messages WHERE lease IS NOT NULL OFFSET %s LIMIT 1",
        (limit - 1,),
    ).fetchone()


def expired(db):
    return db.execute(f"""
        SELECT lease FROM notifications.messages WHERE {ACTIVE} AND lease IS NOT NULL
        AND available_at<=now() ORDER BY available_at LIMIT 1
        FOR UPDATE SKIP LOCKED""").fetchone()


def release(db, lease):
    db.execute(
        "UPDATE notifications.messages SET lease=NULL,available_at=now() WHERE lease=%s", (lease,)
    )


def audit(db, lease, outcome, count):
    if count:
        db.execute(
            "INSERT INTO notifications.attempts(lease,outcome,batch_size) VALUES (%s,%s,%s)",
            (lease, outcome, count),
        )


def deliver(db, lease):
    # This commit is the in-app delivery. An old or redelivered lease matches no rows.
    count = db.execute(
        f"""
        UPDATE notifications.messages SET delivered_at=clock_timestamp(),lease=NULL
        WHERE lease=%s AND {ACTIVE}""",
        (lease,),
    ).rowcount
    audit(db, lease, "delivered", count)
    return count


def retry(db, lease, maximum, *, timeout=False):
    rows = db.execute(
        f"""
        UPDATE notifications.messages SET failures=failures+1,lease=NULL,
          available_at=now() + (least(900,power(2,least(failures,9))*5)+random()*3)*interval '1 second',
          dead_at=CASE WHEN failures+1 >= %s THEN now() END
        WHERE lease=%s AND {ACTIVE} RETURNING dead_at""",
        (maximum, lease),
    ).fetchall()
    outcome = "dead" if any(r["dead_at"] for r in rows) else ("expired" if timeout else "retry")
    audit(db, lease, outcome, len(rows))
    return outcome


def replay(db, event_id, recipient, audience):
    count = db.execute(
        """
        UPDATE notifications.messages SET dead_at=NULL,available_at=now(),failures=0
        WHERE event_id=%s AND recipient_id=%s AND audience=%s AND dead_at IS NOT NULL
        AND delivered_at IS NULL""",
        (event_id, recipient, audience),
    ).rowcount
    audit(db, uuid4(), "replay", count)
    return count
