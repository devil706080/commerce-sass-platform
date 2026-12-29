from uuid import uuid4
import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from catalogue.repositories.database import connect, quote_identifier
from catalogue.api.schemas.product import Product, ProductCreate, ProductUpdate

PRODUCT_FIELDS = (
    "id", "sku", "name", "description", "price_cents", "published",
    "manufacturer", "composition", "strength", "dosage_form", "pack_size", "prescription_required",
    "product_type", "ingredients", "delivery_days", "recommendation_url",
)
PRODUCT_COLUMNS = ", ".join(PRODUCT_FIELDS)


def product_from_row(row) -> Product:
    return Product.model_validate(dict(zip(PRODUCT_FIELDS, row, strict=True)))


class ProductRepository:
    def __init__(self, settings):
        self.settings = settings
        self.schema = quote_identifier(settings.schema_name)
        self.table = f"{quote_identifier(settings.schema_name)}.products"

    def list(self, search, published, limit, offset, category_slug=None):
        clauses, params = [], []
        if search:
            clauses.append("(name ILIKE %s OR sku ILIKE %s)"); params.extend([f"%{search}%", f"%{search}%"])
        if published is not None:
            clauses.append("published = %s"); params.append(published)
        if category_slug:
            clauses.append(
                f"EXISTS (SELECT 1 FROM {self.schema}.product_categories pc "
                f"JOIN {self.schema}.categories c ON c.id = pc.category_id "
                f"WHERE pc.product_id = products.id AND c.slug = %s)"
            )
            params.append(category_slug)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with connect(self.settings) as db:
            rows = db.execute(f"SELECT {PRODUCT_COLUMNS} FROM {self.table}{where} ORDER BY name LIMIT %s OFFSET %s", [*params, limit, offset]).fetchall()
        return [product_from_row(r) for r in rows]

    def get(self, product_id) -> Product:
        with connect(self.settings) as db:
            row = db.execute(f"SELECT {PRODUCT_COLUMNS} FROM {self.table} WHERE id = %s", (product_id,)).fetchone()
        if row is None:
            raise LookupError("Product not found")
        return product_from_row(row)

    def _assign(self, db, product_id, category_id):
        db.execute(
            f"INSERT INTO {self.schema}.product_categories(product_id,category_id) VALUES (%s,%s) "
            "ON CONFLICT (product_id) DO UPDATE SET category_id=excluded.category_id",
            (product_id, category_id),
        )

    @staticmethod
    def _columns(payload: ProductCreate):
        values = payload.model_dump(exclude={"category_id"})
        values["ingredients"] = Jsonb(values["ingredients"]) if values["ingredients"] else None
        return values

    def create(self, payload: ProductCreate) -> Product:
        values = self._columns(payload)
        product_id = uuid4()
        try:
            with connect(self.settings) as db:
                placeholders = ", ".join(["%s"] * len(values))
                row = db.execute(
                    f"INSERT INTO {self.table} (id, {', '.join(values)}) VALUES (%s, {placeholders}) "
                    f"RETURNING {PRODUCT_COLUMNS}", [product_id, *values.values()],
                ).fetchone()
                self._assign(db, product_id, payload.category_id)
                return product_from_row(row)
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("A product with this SKU already exists") from exc
        except psycopg.errors.ForeignKeyViolation as exc:
            raise LookupError("Category not found") from exc

    def update(self, product_id, payload: ProductUpdate) -> Product:
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise ValueError("At least one product field is required")
        try:
            with connect(self.settings) as db:
                current = db.execute(
                    f"SELECT {PRODUCT_COLUMNS}, (SELECT category_id FROM {self.schema}.product_categories "
                    f"WHERE product_id = products.id) FROM {self.table} WHERE id = %s FOR UPDATE",
                    (product_id,),
                ).fetchone()
                if not current:
                    raise LookupError("Product not found")
                fields = product_from_row(current[:-1]).model_dump(exclude={"id", "composition", "strength"})
                fields["category_id"] = current[-1]
                fields.update(changes)
                if changes.get("prescription_required") and "published" not in changes:
                    fields["published"] = False
                validated = ProductCreate.model_validate(fields)
                values = self._columns(validated)
                assignments = ", ".join(f"{key} = %s" for key in values)
                row = db.execute(
                    f"UPDATE {self.table} SET {assignments}, composition=NULL, strength=NULL "
                    f"WHERE id = %s RETURNING {PRODUCT_COLUMNS}", [*values.values(), product_id],
                ).fetchone()
                if validated.category_id != current[-1]:
                    self._assign(db, product_id, validated.category_id)
                return product_from_row(row)
        except ValidationError as exc:
            raise ValueError("Check required product details. " + exc.errors()[0]["msg"]) from exc
        except psycopg.errors.ForeignKeyViolation as exc:
            raise LookupError("Category not found") from exc

    def delete(self, product_id) -> None:
        with connect(self.settings) as db:
            result = db.execute(f"DELETE FROM {self.table} WHERE id = %s", (product_id,))
            if result.rowcount == 0:
                raise LookupError("Product not found")
            db.commit()

    def categories(self, product_id):
        with connect(self.settings) as db:
            return db.execute(f"SELECT c.id,c.name,c.slug,c.description,c.icon_key FROM {self.schema}.categories c JOIN {self.schema}.product_categories pc ON pc.category_id=c.id WHERE pc.product_id=%s ORDER BY c.name", (product_id,)).fetchall()

    def public_categories(self):
        with connect(self.settings) as db:
            rows = db.execute(
                f"SELECT c.id,c.name,c.slug,c.description,c.icon_key FROM {self.schema}.categories c "
                f"WHERE EXISTS (SELECT 1 FROM {self.schema}.product_categories pc "
                f"JOIN {self.table} p ON p.id = pc.product_id "
                f"WHERE pc.category_id = c.id AND p.published = TRUE) "
                "ORDER BY c.name"
            ).fetchall()
        return rows

    def attach_category(self, product_id, category_id):
        try:
            with connect(self.settings) as db:
                if not db.execute(f"SELECT id FROM {self.table} WHERE id=%s FOR UPDATE", (product_id,)).fetchone():
                    raise LookupError("Product not found")
                self._assign(db, product_id, category_id)
        except psycopg.errors.ForeignKeyViolation as exc:
            raise LookupError("Category not found") from exc
