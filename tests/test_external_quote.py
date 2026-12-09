import unittest
from decimal import Decimal

from utils.external_quote import calculate


class ExternalQuoteTests(unittest.TestCase):
    def test_unit_and_project_costs(self):
        result = calculate(
            10,
            materials=[dict(price="0,50", quantity=2), dict(price=1, quantity=1)],
            unit_extras=[dict(price="0.30", quantity=1)],
            hourly=30, minutes=6, print_rate="0.10", sides=2,
            project_hours=2, project_extras=[dict(price=20)],
        )
        self.assertEqual(result["unit"]["materials"], Decimal("2"))
        self.assertEqual(result["unit"]["labor"], Decimal("3"))
        self.assertEqual(result["unit"]["printing"], Decimal("0.2"))
        self.assertEqual(result["unit_cost"], Decimal("5.5"))
        self.assertEqual(result["project"]["labor"], Decimal("60"))
        self.assertEqual(result["production"], Decimal("135"))

    def test_suggested_price_reaches_margin_after_fees_and_taxes(self):
        result = calculate(4, unit_extras=[dict(price=10, quantity=1)], commission=10, tax=6, margin=24,
                           fixed_fee=5, freight=15)
        # base 60 / (1 - 0.40) = 100 → 25,00 per unit
        self.assertEqual(result["suggested_unit"], Decimal("25.00"))
        suggested = result["suggested"]
        self.assertEqual(suggested["total"], Decimal("100.00"))
        self.assertEqual(suggested["commission"], Decimal("10"))
        self.assertEqual(suggested["tax"], Decimal("6"))
        self.assertEqual(suggested["profit"], Decimal("24"))
        # minimum: 60 / 0.84 = 71.43 → 17,86 per unit (rounded up)
        self.assertEqual(result["minimum_unit"], Decimal("17.86"))
        self.assertGreaterEqual(result["minimum_unit"] * 4 * Decimal("0.84"), Decimal("60"))

    def test_price_rounds_up_to_the_cent(self):
        result = calculate(3, unit_extras=[dict(price=1, quantity=1)], margin=10)
        self.assertEqual(result["suggested_unit"], Decimal("1.12"))
        self.assertGreaterEqual(result["suggested"]["margin"], Decimal("10"))

    def test_chosen_price_shows_loss(self):
        result = calculate(2, unit_extras=[dict(price=10, quantity=1)], unit_price="8,00")
        self.assertEqual(result["chosen"]["total"], Decimal("16.00"))
        self.assertEqual(result["chosen"]["profit"], Decimal("-4.00"))

    def test_empty_project_costs_nothing(self):
        result = calculate(1)
        self.assertEqual(result["suggested_unit"], Decimal("0"))
        self.assertEqual(result["suggested"]["margin"], Decimal("0"))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate(0)
        with self.assertRaises(ValueError):
            calculate(1.5)
        with self.assertRaises(ValueError):
            calculate(1, commission=50, tax=20, margin=30)
        with self.assertRaises(ValueError):
            calculate(1, unit_price="abc")


if __name__ == "__main__":
    unittest.main()
