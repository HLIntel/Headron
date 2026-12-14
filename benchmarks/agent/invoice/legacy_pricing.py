from decimal import Decimal

# The pre-2025 price rules, kept for re-issuing old invoices. invoice.py does not use them.
LEGACY_CODES = {"SAVE10": Decimal("0.10")}


def legacy_discount(subtotal: Decimal, code: str | None) -> Decimal:
    """The old flat-fraction discount, with no minimum."""
    return subtotal * LEGACY_CODES.get(code or "", Decimal("0"))
