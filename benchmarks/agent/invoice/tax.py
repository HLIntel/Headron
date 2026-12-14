from decimal import Decimal

RATES = {"US-CA": Decimal("0.0725"), "US-OR": Decimal("0"), "DE": Decimal("0.19")}


def tax(amount: Decimal, region: str) -> Decimal:
    """The region's sales tax on `amount`, unrounded."""
    return amount * RATES[region]
