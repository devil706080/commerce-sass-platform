from uuid import UUID

# Also suppress routine staff updates already delivered before the relay policy changed.
VISIBLE = """
    audience=%(audience)s AND recipient_id=%(recipient)s AND delivered_at IS NOT NULL
    AND (audience <> 'staff' OR event_type NOT IN
         ('order.packed.v1','order.out_for_delivery.v1','order.delivered.v1'))
"""


def unread_count(db, owner):
    return db.execute(
        f"SELECT count(*) AS n FROM notifications.messages WHERE {VISIBLE} AND read_at IS NULL",
        owner,
    ).fetchone()["n"]


def page(db, owner, cursor: UUID | None, limit: int):
    params = owner | {"limit": limit + 1}
    boundary = ""
    if cursor:
        last = db.execute(
            f"SELECT occurred_at FROM notifications.messages WHERE {VISIBLE} AND event_id=%(id)s",
            owner | {"id": cursor},
        ).fetchone()
        if not last:
            raise LookupError
        params.update(id=cursor, stamp=last["occurred_at"])
        boundary = (
            "AND (occurred_at < %(stamp)s OR (occurred_at = %(stamp)s AND event_id > %(id)s))"
        )
    rows = db.execute(
        f"""
        SELECT event_id,event_type,aggregate_id,delivered_at,occurred_at,read_at FROM notifications.messages
        WHERE {VISIBLE} {boundary} ORDER BY occurred_at DESC,event_id LIMIT %(limit)s
    """,
        params,
    ).fetchall()
    return {
        "items": rows[:limit],
        "next_cursor": rows[limit - 1]["event_id"] if len(rows) > limit else None,
        "unread": unread_count(db, owner),
    }


def mark_read(db, owner, event_id: UUID | None):
    params = owner.copy()
    condition = "AND read_at IS NULL"
    if event_id:
        params["id"] = event_id
        condition = "AND event_id=%(id)s"
    changed = db.execute(
        f"""
        UPDATE notifications.messages SET read_at=coalesce(read_at,statement_timestamp())
        WHERE {VISIBLE} {condition}""",
        params,
    ).rowcount
    if event_id and not changed:
        raise LookupError
    return {"unread": unread_count(db, owner)}
