from decimal import Decimal

# Flat rates by region; free once an order is over the threshold. Not part of an invoice total.
FLAT = {"US-CA": Decimal("7.50"), "US-OR": Decimal("7.50"), "DE": Decimal("9.90")}
FREE_OVER = Decimal("100.00")


def shipping(subtotal: Decimal, region: str) -> Decimal:
    """The shipping charge for an order of `subtotal` to `region`."""
    return Decimal("0") if subtotal > FREE_OVER else FLAT[region]
