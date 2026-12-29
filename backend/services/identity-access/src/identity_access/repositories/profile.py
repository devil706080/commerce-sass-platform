from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb


class CustomerProfile:
    def __init__(self, db: Connection[dict[str, Any]], customer_id: UUID):
        self.db = db
        self.owner = customer_id

    def read(self) -> dict[str, Any]:
        profile = self.db.execute(
            "SELECT display_name AS name, email, phone FROM customer_memberships WHERE customer_id=%s",
            (self.owner,),
        ).fetchone()
        if not profile:
            raise LookupError("Customer unavailable")
        profile["addresses"] = self.db.execute(
            "SELECT id,label,address,is_default FROM customer_addresses WHERE customer_id=%s "
            "ORDER BY is_default DESC,created_at,id", (self.owner,),
        ).fetchall()
        return profile

    def update(self, name: str, phone: str) -> None:
        self.db.execute(
            "UPDATE customer_memberships SET display_name=%s,phone=%s WHERE customer_id=%s",
            (name, phone or None, self.owner),
        )

    def save_address(self, address_id: UUID | None, label: str, address: dict[str, str],
                     make_default: bool) -> bool:
        if make_default:
            self.db.execute(
                "UPDATE customer_addresses SET is_default=false WHERE customer_id=%s AND is_default",
                (self.owner,),
            )
        if address_id is None:
            self.db.execute(
                "INSERT INTO customer_addresses(customer_id,label,address,is_default) "
                "VALUES (%s,%s,%s,NOT EXISTS (SELECT 1 FROM customer_addresses "
                "WHERE customer_id=%s AND is_default))",
                (self.owner, label, Jsonb(address), self.owner),
            )
            return True
        return self.db.execute(
            "UPDATE customer_addresses SET label=%s,address=%s,is_default=(is_default OR %s) "
            "WHERE customer_id=%s AND id=%s",
            (label, Jsonb(address), make_default, self.owner, address_id),
        ).rowcount == 1

    def delete_address(self, address_id: UUID) -> bool:
        deleted = self.db.execute(
            "DELETE FROM customer_addresses WHERE customer_id=%s AND id=%s RETURNING is_default",
            (self.owner, address_id),
        ).fetchone()
        if deleted and deleted["is_default"]:
            self.db.execute(
                "UPDATE customer_addresses SET is_default=true WHERE id=(SELECT id FROM "
                "customer_addresses WHERE customer_id=%s ORDER BY created_at,id LIMIT 1)",
                (self.owner,),
            )
        return deleted is not None
