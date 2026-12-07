"""Compatibility entry point for existing Inventory migration commands."""

from inventory.migrations.runner import migrate


if __name__ == "__main__":
    migrate()
