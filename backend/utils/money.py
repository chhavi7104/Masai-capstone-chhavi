from decimal import ROUND_HALF_UP, Decimal

from config import settings

CENT = Decimal("0.01")


def q(value) -> Decimal:
    """Quantize to 2 decimal places (half-up) - the only rounding used for money."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def compute_totals(subtotal: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Return (delivery_fee, tax_amount, total) for a subtotal. Server-side single source of truth."""
    subtotal = q(subtotal)
    if subtotal <= 0:
        return q(0), q(0), q(0)
    fee = q(0) if subtotal >= settings.FREE_DELIVERY_ABOVE else q(settings.DELIVERY_FEE)
    tax = q(subtotal * settings.TAX_RATE_PERCENT / Decimal(100))
    return fee, tax, q(subtotal + fee + tax)
