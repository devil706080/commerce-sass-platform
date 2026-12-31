import logging
import os
import ssl

import pika
from pydantic import ValidationError

from notifications.config.settings import number, required
from notifications.domain import Batch
from notifications.services.delivery import consume

QUEUE = "notifications.inapp.v1"
DEAD = QUEUE + ".dead"
log = logging.getLogger(__name__)


def connection():
    host = required("NOTIFICATIONS_MQ_HOST")
    tls = os.getenv("NOTIFICATIONS_MQ_TLS", "true") != "false"
    return pika.BlockingConnection(
        pika.ConnectionParameters(
            host=host,
            port=number("NOTIFICATIONS_MQ_PORT", 5671 if tls else 5672, 65535),
            virtual_host=required("NOTIFICATIONS_MQ_VHOST"),
            credentials=pika.PlainCredentials(
                required("NOTIFICATIONS_MQ_USER"), required("NOTIFICATIONS_MQ_PASSWORD", 32)
            ),
            ssl_options=pika.SSLOptions(ssl.create_default_context(), host) if tls else None,
            heartbeat=60,
            blocked_connection_timeout=10,
            socket_timeout=5,
            stack_timeout=12,
        )
    )


def channel(conn):
    ch = conn.channel()
    ch.queue_declare(
        queue=DEAD, durable=True, arguments={"x-queue-type": "quorum", "x-max-length": 10000}
    )
    ch.queue_declare(
        queue=QUEUE,
        durable=True,
        arguments={
            "x-queue-type": "quorum",
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": DEAD,
            "x-max-length": number("NOTIFICATIONS_QUEUE_LIMIT", 10000, 1000000),
            "x-overflow": "reject-publish",
        },
    )
    return ch


def publish(ch, batch):
    ch.basic_publish(
        exchange="",
        routing_key=QUEUE,
        mandatory=True,
        properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
        body=batch.model_dump_json().encode(),
    )


def receive(ch, directory, maximum):
    def handler(channel, method, properties, body):
        try:
            if len(body) > 1024:
                raise ValueError("Oversize message")
            batch = Batch.model_validate_json(body)
        except ValidationError, ValueError:
            channel.basic_reject(method.delivery_tag, requeue=False)
            return
        try:
            consume(batch, directory.resolve(batch.hostname), maximum)
        except Exception as exc:  # noqa: BLE001 - leave recovery to the durable lease
            log.warning("Batch deferred error=%s", type(exc).__name__)
            # The authoritative retry state or an expiring lease remains in PostgreSQL.
            channel.basic_reject(method.delivery_tag, requeue=False)
            return
        channel.basic_ack(method.delivery_tag)

    ch.basic_qos(prefetch_count=1)
    ch.basic_consume(queue=QUEUE, on_message_callback=handler)
    ch.start_consuming()
