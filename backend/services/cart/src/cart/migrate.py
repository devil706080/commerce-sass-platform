"""Compatibility entry point for existing Cart migration commands."""

from cart.migrations.runner import migrate

if __name__ == "__main__":
    migrate()
