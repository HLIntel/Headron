from decimal import Decimal

from invoice import total


def test_no_code_is_price_plus_tax():
    assert total([("20.00", 2)], "US-CA") == Decimal("42.90")


def test_a_code_below_its_minimum_takes_nothing():
    assert total([("49.99", 1)], "US-OR", "save10") == Decimal("49.99")


def test_a_code_above_its_minimum_takes_its_percent():
    assert total([("30.00", 2)], "US-OR", "SAVE10") == Decimal("54.00")


def test_a_code_applies_once_the_subtotal_reaches_its_minimum():
    assert total([("25.00", 2)], "US-OR", "save10") == Decimal("45.00")


def test_tax_is_on_the_discounted_amount():
    assert total([("100.00", 2)], "DE", "SAVE25") == Decimal("178.50")
