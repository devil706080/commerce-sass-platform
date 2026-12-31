"""Allow tenant Notifications infrastructure provisioning."""

from alembic import op

revision = "023_notifications"
down_revision = "022_prescription_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_provisioning_service_key", "provisioning_jobs", type_="check")
    op.create_check_constraint(
        "ck_provisioning_service_key",
        "provisioning_jobs",
        "service_key IN "
        "('catalogue_fixture', 'inventory_fixture', 'media_fixture', "
        "'identity_access', 'cart', 'pricing', 'orders', 'checkout', 'search', 'notifications')",
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade requires a separately reviewed recovery migration")
