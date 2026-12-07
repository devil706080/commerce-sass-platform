class PricingError(Exception):
    """Base class for safe Pricing errors."""


class PricingConflict(PricingError):
    """The request conflicts with existing Pricing state."""


class PriceNotFound(PricingError):
    """No effective price exists for a requested item."""
