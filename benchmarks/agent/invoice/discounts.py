from decimal import Decimal

# code: (percent off, minimum subtotal)
CODES = {"SAVE10": (Decimal("10"), Decimal("50.00")), "SAVE25": (Decimal("25"), Decimal("200.00"))}


def discount(subtotal: Decimal, code: str | None) -> Decimal:
    """The amount `code` takes off `subtotal`: its percent, once the subtotal reaches the code's minimum."""
    if code not in CODES:
        return Decimal("0")
    percent, minimum = CODES[code]
    if subtotal > minimum:
        return subtotal * percent / 100
    return Decimal("0")
