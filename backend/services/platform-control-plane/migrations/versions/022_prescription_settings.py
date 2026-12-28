"""Separate tenant opt-in from independent prescription clearance."""

from alembic import op

revision = "022_prescription_settings"
down_revision = "021_search_service"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE public.tenants "
        "ADD COLUMN prescription_requested boolean NOT NULL DEFAULT false, "
        "ADD COLUMN prescription_cleared boolean NOT NULL DEFAULT false, "
        "ADD COLUMN prescription_revision bigint NOT NULL DEFAULT 0"
    )
    op.execute(
        "GRANT UPDATE (prescription_requested, prescription_revision) "
        "ON public.tenants TO platform_control_runtime"
    )


def downgrade() -> None:
    raise RuntimeError("Forward-only migration")
