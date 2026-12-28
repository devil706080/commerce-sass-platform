"""Allow tenant Search infrastructure provisioning."""

from alembic import op

revision = "021_search_service"
down_revision = "020_checkout_service"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_provisioning_service_key", "provisioning_jobs", type_="check")
    op.create_check_constraint(
        "ck_provisioning_service_key",
        "provisioning_jobs",
        "service_key IN "
        "('catalogue_fixture', 'inventory_fixture', 'media_fixture', "
        "'identity_access', 'cart', 'pricing', 'orders', 'checkout', 'search')",
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade requires a separately reviewed recovery migration")
