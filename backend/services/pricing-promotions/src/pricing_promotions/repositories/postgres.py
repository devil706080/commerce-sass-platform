import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from pricing_promotions.config.settings import Settings
from pricing_promotions.domain.models import (
    PriceKey,
    PriceQuote,
    PriceSchedule,
    QuoteLine,
    RequestedItem,
    ScheduleCommand,
)
from pricing_promotions.domain.errors import PricingConflict


def identifier(value: str) -> str:
    if not value or not value.replace("_", "").isalnum():
        raise ValueError("invalid SQL identifier")
    return f'"{value}"'


def _schedule(row: Mapping[str, Any]) -> PriceSchedule:
    return PriceSchedule(
        id=row["id"],
        product_id=row["product_id"],
        variant_id=row["variant_id"],
        currency=row["currency"],
        mrp_minor=row["mrp_minor"],
        selling_price_minor=row["selling_price_minor"],
        valid_from=row["valid_from"],
        valid_until=row["valid_until"],
        created_by_subject=row["created_by_subject"],
        created_at=row["created_at"],
        price_kind=row.get("price_kind", "LEGACY"),
        offer_label=row.get("offer_label"),
        stopped_at=row.get("stopped_at"),
    )


def _quote(row: Mapping[str, Any], lines: Sequence[Mapping[str, Any]]) -> PriceQuote:
    return PriceQuote(
        id=row["id"],
        currency=row["currency"],
        subtotal_mrp_minor=row["subtotal_mrp_minor"],
        discount_minor=row["discount_minor"],
        total_minor=row["total_minor"],
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        lines=tuple(
            QuoteLine(
                product_id=line["product_id"],
                variant_id=line["variant_id"],
                quantity=line["quantity"],
                unit_mrp_minor=line["unit_mrp_minor"],
                unit_selling_price_minor=line["unit_selling_price_minor"],
                line_mrp_minor=line["line_mrp_minor"],
                line_discount_minor=line["line_discount_minor"],
                line_total_minor=line["line_total_minor"],
            )
            for line in lines
        ),
    )


class PostgresPricingRepository:
    def __init__(self, settings: Settings):
        if not settings.database_url:
            raise RuntimeError("Pricing database is not configured")
        self.database_url = settings.database_url
        self.schema = identifier(settings.schema_name)

    def _connection(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def create_schedule(
        self,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule:
        return self._write_schedule(
            command, idempotency_key=idempotency_key, request_hash=request_hash, subject=subject
        )

    def replace_offer(
        self,
        schedule_id: UUID,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule:
        return self._write_schedule(
            command,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            subject=subject,
            replaces_offer_id=schedule_id,
        )

    def _write_schedule(
        self,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
        replaces_offer_id: UUID | None = None,
    ) -> PriceSchedule:
        with self._connection() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pricing-schedule-idempotency:{idempotency_key}",),
            )
            existing = connection.execute(
                f"SELECT * FROM {self.schema}.price_schedules WHERE idempotency_key=%s",
                (idempotency_key,),
            ).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    raise PricingConflict("Idempotency key was reused with different input")
                return _schedule(existing)

            if command.price_kind == "OFFER" and (
                command.valid_until is None or command.valid_until <= datetime.now(UTC)
            ):
                raise PricingConflict("An offer must end in the future")

            resource_key = f"{command.product_id}:{command.variant_id}:{command.currency}"
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pricing-schedule-resource:{resource_key}",),
            )
            if replaces_offer_id is not None:
                original = connection.execute(
                    f"SELECT s.* FROM {self.schema}.price_schedules s WHERE s.id=%s "
                    "AND s.price_kind='OFFER' AND s.product_id=%s "
                    "AND s.variant_id IS NOT DISTINCT FROM %s AND s.currency=%s "
                    "AND s.valid_until>clock_timestamp() "
                    f"AND NOT EXISTS (SELECT 1 FROM {self.schema}.price_schedule_stops "
                    "WHERE schedule_id=s.id)",
                    (replaces_offer_id, command.product_id, command.variant_id, command.currency),
                ).fetchone()
                if original is None:
                    raise PricingConflict(
                        "Offer has ended or changed. Refresh before editing again."
                    )
                now = connection.execute("SELECT clock_timestamp() AS now").fetchone()
                if now is None:
                    raise RuntimeError("Database clock unavailable")
                # Edits apply from now, preserving the old offer's historical period.
                command = replace(command, valid_from=max(command.valid_from, now["now"]))
                if command.valid_until is None or command.valid_until <= command.valid_from:
                    raise PricingConflict("The edited offer must end after its new start")
                connection.execute(
                    f"INSERT INTO {self.schema}.price_schedule_stops "
                    "(schedule_id,stopped_by_subject,idempotency_key,stopped_at) VALUES (%s,%s,%s,%s)",
                    (replaces_offer_id, subject, idempotency_key, now["now"]),
                )
            if command.price_kind == "BASE":
                # Append a revision; old prices and quote snapshots remain immutable.
                # Reject a regular-price change that would invalidate an outstanding offer.
                incompatible = connection.execute(
                    f"SELECT 1 FROM {self.schema}.price_schedules s "
                    f"LEFT JOIN {self.schema}.price_schedule_stops stop ON stop.schedule_id=s.id "
                    "WHERE s.product_id=%s AND s.variant_id IS NOT DISTINCT FROM %s "
                    "AND s.currency=%s AND s.price_kind='OFFER' AND stop.schedule_id IS NULL "
                    "AND s.valid_until>clock_timestamp() "
                    "AND (s.selling_price_minor>%s OR s.mrp_minor<>%s) LIMIT 1",
                    (
                        command.product_id,
                        command.variant_id,
                        command.currency,
                        command.selling_price_minor,
                        command.mrp_minor,
                    ),
                ).fetchone()
                if incompatible:
                    raise PricingConflict(
                        "End conflicting offers before changing the regular price"
                    )
            elif command.price_kind == "OFFER":
                base = connection.execute(
                    f"SELECT * FROM {self.schema}.price_schedules WHERE product_id=%s "
                    "AND variant_id IS NOT DISTINCT FROM %s AND currency=%s "
                    "AND price_kind='BASE' ORDER BY valid_from DESC,created_at DESC,id DESC LIMIT 1",
                    (command.product_id, command.variant_id, command.currency),
                ).fetchone()
                if not base:
                    raise PricingConflict("Set a regular price before scheduling an offer")
                if (
                    command.mrp_minor != base["mrp_minor"]
                    or command.selling_price_minor > base["selling_price_minor"]
                ):
                    raise PricingConflict(
                        "Offer must use regular MRP and not exceed regular selling price"
                    )
            overlap = (
                None
                if command.price_kind == "BASE"
                else connection.execute(
                    f"SELECT 1 FROM {self.schema}.price_schedules s "
                    "WHERE product_id=%s AND variant_id IS NOT DISTINCT FROM %s AND currency=%s "
                    "AND price_kind=%s "
                    f"AND NOT EXISTS (SELECT 1 FROM {self.schema}.price_schedule_stops "
                    "WHERE schedule_id=s.id) "
                    "AND tstzrange(valid_from, valid_until, '[)') && tstzrange(%s, %s, '[)') "
                    "LIMIT 1",
                    (
                        command.product_id,
                        command.variant_id,
                        command.currency,
                        command.price_kind,
                        command.valid_from,
                        command.valid_until,
                    ),
                ).fetchone()
            )
            if overlap:
                raise PricingConflict("Price schedule overlaps an existing schedule")
            row = connection.execute(
                f"INSERT INTO {self.schema}.price_schedules "
                "(product_id,variant_id,currency,mrp_minor,selling_price_minor,valid_from,"
                "valid_until,idempotency_key,request_hash,created_by_subject,price_kind,offer_label) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    command.product_id,
                    command.variant_id,
                    command.currency,
                    command.mrp_minor,
                    command.selling_price_minor,
                    command.valid_from,
                    command.valid_until,
                    idempotency_key,
                    request_hash,
                    subject,
                    command.price_kind,
                    command.offer_label,
                ),
            ).fetchone()
            if row is None:
                raise RuntimeError("Price schedule insert returned no row")
            return _schedule(row)

    def list_schedules(
        self,
        *,
        product_id: UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[PriceSchedule, ...]:
        with self._connection() as connection:
            if product_id is None:
                rows = connection.execute(
                    f"SELECT s.*,stop.stopped_at FROM {self.schema}.price_schedules s "
                    f"LEFT JOIN {self.schema}.price_schedule_stops stop ON stop.schedule_id=s.id "
                    "ORDER BY s.created_at DESC,s.id DESC LIMIT %s OFFSET %s",
                    (limit, offset),
                ).fetchall()
            else:
                rows = connection.execute(
                    f"SELECT s.*,stop.stopped_at FROM {self.schema}.price_schedules s "
                    f"LEFT JOIN {self.schema}.price_schedule_stops stop ON stop.schedule_id=s.id "
                    "WHERE product_id=%s ORDER BY valid_from DESC,s.id DESC LIMIT %s OFFSET %s",
                    (product_id, limit, offset),
                ).fetchall()
            return tuple(_schedule(row) for row in rows)

    def current_prices(
        self,
        items: tuple[RequestedItem, ...],
        *,
        currency: str,
        effective_at: datetime,
    ) -> dict[PriceKey, PriceSchedule]:
        requested = json.dumps(
            [
                {
                    "product_id": str(item.product_id),
                    "variant_id": str(item.variant_id) if item.variant_id else None,
                }
                for item in items
            ]
        )
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT DISTINCT ON (requested.product_id,requested.variant_id) schedule.* "
                f"FROM {self.schema}.price_schedules schedule "
                "JOIN jsonb_to_recordset(%s::jsonb) "
                "AS requested(product_id uuid,variant_id uuid) "
                "ON schedule.product_id=requested.product_id "
                "AND schedule.variant_id IS NOT DISTINCT FROM requested.variant_id "
                "WHERE schedule.currency=%s AND schedule.valid_from<=%s "
                "AND (schedule.valid_until IS NULL OR schedule.valid_until>%s) "
                f"AND NOT EXISTS (SELECT 1 FROM {self.schema}.price_schedule_stops stop "
                "WHERE stop.schedule_id=schedule.id AND stop.stopped_at<=%s) "
                "ORDER BY requested.product_id,requested.variant_id,"
                "CASE schedule.price_kind WHEN 'OFFER' THEN 0 WHEN 'BASE' THEN 1 ELSE 2 END,"
                "schedule.valid_from DESC,schedule.created_at DESC,schedule.id DESC",
                (requested, currency, effective_at, effective_at, effective_at),
            ).fetchall()
        return {PriceKey(row["product_id"], row["variant_id"]): _schedule(row) for row in rows}

    def stop_offer(self, schedule_id: UUID, *, idempotency_key: str, subject: str) -> PriceSchedule:
        with self._connection() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pricing-stop:{idempotency_key}",),
            )
            row = connection.execute(
                f"SELECT * FROM {self.schema}.price_schedules WHERE id=%s",
                (schedule_id,),
            ).fetchone()
            if not row or row["price_kind"] != "OFFER":
                raise PricingConflict("Offer not found")
            resource_key = f"{row['product_id']}:{row['variant_id']}:{row['currency']}"
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pricing-schedule-resource:{resource_key}",),
            )
            existing = connection.execute(
                f"SELECT * FROM {self.schema}.price_schedule_stops WHERE idempotency_key=%s",
                (idempotency_key,),
            ).fetchone()
            if existing and existing["schedule_id"] != schedule_id:
                raise PricingConflict("Idempotency key was reused with different input")
            connection.execute(
                f"INSERT INTO {self.schema}.price_schedule_stops "
                "(schedule_id,stopped_by_subject,idempotency_key) VALUES (%s,%s,%s) "
                "ON CONFLICT (schedule_id) DO NOTHING",
                (schedule_id, subject, idempotency_key),
            )
            stop = connection.execute(
                f"SELECT stopped_at FROM {self.schema}.price_schedule_stops WHERE schedule_id=%s",
                (schedule_id,),
            ).fetchone()
            return _schedule({**row, "stopped_at": stop["stopped_at"] if stop else None})

    def quote_for_idempotency(
        self,
        *,
        idempotency_key: str,
        request_hash: str,
    ) -> PriceQuote | None:
        with self._connection() as connection:
            row = connection.execute(
                f"SELECT * FROM {self.schema}.price_quotes WHERE idempotency_key=%s",
                (idempotency_key,),
            ).fetchone()
            if row is None:
                return None
            if row["request_hash"] != request_hash:
                raise PricingConflict("Idempotency key was reused with different input")
            lines = connection.execute(
                f"SELECT * FROM {self.schema}.price_quote_lines WHERE quote_id=%s ORDER BY id",
                (row["id"],),
            ).fetchall()
            return _quote(row, lines)

    def create_quote(
        self,
        quote: PriceQuote,
        *,
        idempotency_key: str,
        request_hash: str,
    ) -> PriceQuote:
        with self._connection() as connection:
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pricing-quote-idempotency:{idempotency_key}",),
            )
            existing = connection.execute(
                f"SELECT * FROM {self.schema}.price_quotes WHERE idempotency_key=%s",
                (idempotency_key,),
            ).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    raise PricingConflict("Idempotency key was reused with different input")
                lines = connection.execute(
                    f"SELECT * FROM {self.schema}.price_quote_lines WHERE quote_id=%s ORDER BY id",
                    (existing["id"],),
                ).fetchall()
                return _quote(existing, lines)
            connection.execute(
                f"INSERT INTO {self.schema}.price_quotes "
                "(id,idempotency_key,request_hash,currency,subtotal_mrp_minor,discount_minor,"
                "total_minor,expires_at,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    quote.id,
                    idempotency_key,
                    request_hash,
                    quote.currency,
                    quote.subtotal_mrp_minor,
                    quote.discount_minor,
                    quote.total_minor,
                    quote.expires_at,
                    quote.created_at,
                ),
            )
            with connection.cursor() as cursor:
                cursor.executemany(
                    f"INSERT INTO {self.schema}.price_quote_lines "
                    "(quote_id,product_id,variant_id,quantity,unit_mrp_minor,"
                    "unit_selling_price_minor,line_mrp_minor,line_discount_minor,"
                    "line_total_minor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    [
                        (
                            quote.id,
                            line.product_id,
                            line.variant_id,
                            line.quantity,
                            line.unit_mrp_minor,
                            line.unit_selling_price_minor,
                            line.line_mrp_minor,
                            line.line_discount_minor,
                            line.line_total_minor,
                        )
                        for line in quote.lines
                    ],
                )
            return quote
