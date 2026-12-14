from decimal import Decimal

from discounts import discount
from money import cents
from tax import tax


def total(lines: list[tuple[str, int]], region: str, code: str | None = None) -> Decimal:
    """Lines of (unit price, quantity), less the code's discount, plus the region's tax on what remains, to the cent."""
    subtotal = sum((Decimal(price) * qty for price, qty in lines), Decimal("0"))
    net = subtotal - discount(subtotal, code.upper() if code else None)
    return cents(net + tax(net, region))
