from orders.repositories.postgres import OrderRepository


class RelayRepository(OrderRepository):
    def claim(self, lease, limit):
        # Retry failed rows individually so one invalid event cannot park its peers.
        return self.execute("""
            WITH due AS (
                SELECT id FROM {schema}.outbox
                WHERE notification_due <= statement_timestamp() AND published_at IS NULL
                ORDER BY notification_due,id
                LIMIT (SELECT CASE WHEN notification_attempts>0 THEN 1 ELSE %s END
                       FROM {schema}.outbox WHERE notification_due<=statement_timestamp()
                       ORDER BY notification_due,id LIMIT 1) FOR UPDATE SKIP LOCKED
            ), claimed AS (
                UPDATE {schema}.outbox e
                SET notification_lease=%s, notification_due=statement_timestamp()+interval '90 seconds'
                FROM due WHERE e.id=due.id RETURNING e.*
            )
            SELECT e.id,e.order_id,e.event_type,e.created_at,e.notification_attempts,
                   o.snapshot->>'customer_subject' AS subject
            FROM claimed e JOIN {schema}.orders o ON o.id=e.order_id
            ORDER BY e.created_at,e.id
        """, (limit, lease)).fetchall()

    def finish(self, lease, ids, success):
        return self.execute("""
            UPDATE {schema}.outbox SET
                published_at=CASE WHEN %(ok)s THEN clock_timestamp() END,
                notification_lease=NULL,
                notification_attempts=notification_attempts + CASE WHEN %(ok)s THEN 0 ELSE 1 END,
                notification_failed_at=CASE WHEN NOT %(ok)s AND notification_attempts>=19 THEN statement_timestamp() END,
                notification_due=CASE WHEN NOT %(ok)s AND notification_attempts<19 THEN
                    statement_timestamp()+interval '1 second'*(least(1800,power(2,notification_attempts+2))+random()*5) END
            WHERE notification_lease=%(lease)s AND id=ANY(%(ids)s)
        """, {"lease": lease, "ids": ids, "ok": success}).rowcount

    def replay(self, event_id):
        return self.execute("""
            UPDATE {schema}.outbox SET notification_due=statement_timestamp(),notification_failed_at=NULL,
                notification_attempts=0
            WHERE id=%s AND notification_failed_at IS NOT NULL AND published_at IS NULL
        """, (event_id,)).rowcount
