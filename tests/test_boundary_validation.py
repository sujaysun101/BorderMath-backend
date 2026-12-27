import unittest

from tools.estimate_export import Estimate, LineItem, build_rows


class EstimateBoundaryValidationTests(unittest.TestCase):
    def test_rejects_negative_quantity(self):
        with self.assertRaises(ValueError):
            LineItem(description="Visa fee", quantity=-1, unit_price=100.0)

    def test_rejects_negative_unit_price(self):
        with self.assertRaises(ValueError):
            LineItem(description="Visa fee", quantity=1, unit_price=-50.0)

    def test_rejects_negative_tax_rate(self):
        with self.assertRaises(ValueError):
            Estimate(estimate_id="est-1", client="Acme", items=[], tax_rate=-0.05)

    def test_accepts_zero_values(self):
        est = Estimate(
            estimate_id="est-2",
            client="Acme",
            items=[LineItem(description="Fee waiver", quantity=0, unit_price=0.0)],
            tax_rate=0.0,
        )
        rows = build_rows(est)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["grand_total"], 0.0)


if __name__ == "__main__":
    unittest.main()
