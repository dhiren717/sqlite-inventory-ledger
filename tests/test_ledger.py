import tempfile
import unittest
from pathlib import Path

from ledger import Ledger, LedgerError


class LedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.database = Path(temporary_directory.name) / "test.db"
        self.ledger = Ledger(str(self.database))
        self.ledger.initialize()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_add_product_and_stock(self) -> None:
        product_id = self.ledger.add_product("pen-001", "Pen", 2.50, 10, 3)
        self.assertGreater(product_id, 0)

        product = self.ledger.connection.execute(
            "SELECT sku, price_cents, stock_quantity FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        self.assertEqual(product["sku"], "PEN-001")
        self.assertEqual(product["price_cents"], 250)
        self.assertEqual(product["stock_quantity"], 10)

    def test_sale_reduces_stock_and_records_price(self) -> None:
        self.ledger.add_product("PEN-001", "Pen", 2.50, 10)
        customer_id = self.ledger.add_customer("Test Customer")

        sale_id = self.ledger.record_sale(customer_id, [("PEN-001", 3)])

        product = self.ledger.connection.execute(
            "SELECT stock_quantity FROM products WHERE sku = 'PEN-001'"
        ).fetchone()
        item = self.ledger.connection.execute(
            "SELECT quantity, unit_price_cents FROM sale_items WHERE sale_id = ?",
            (sale_id,),
        ).fetchone()
        self.assertEqual(product["stock_quantity"], 7)
        self.assertEqual(item["quantity"], 3)
        self.assertEqual(item["unit_price_cents"], 250)

    def test_sale_rolls_back_on_insufficient_stock(self) -> None:
        self.ledger.add_product("PEN-001", "Pen", 2.50, 1)
        customer_id = self.ledger.add_customer("Test Customer")

        with self.assertRaises(LedgerError):
            self.ledger.record_sale(customer_id, [("PEN-001", 2)])

        product = self.ledger.connection.execute(
            "SELECT stock_quantity FROM products WHERE sku = 'PEN-001'"
        ).fetchone()
        sale_count = self.ledger.connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        self.assertEqual(product["stock_quantity"], 1)
        self.assertEqual(sale_count, 0)

    def test_stock_add_and_low_stock(self) -> None:
        self.ledger.add_product("PEN-001", "Pen", 2.50, 2, 5)
        self.ledger.add_stock("PEN-001", 4)

        product = self.ledger.connection.execute(
            "SELECT stock_quantity FROM products WHERE sku = 'PEN-001'"
        ).fetchone()
        low_stock = self.ledger.list_low_stock()
        self.assertEqual(product["stock_quantity"], 6)
        self.assertEqual(len(low_stock), 0)


if __name__ == "__main__":
    unittest.main()
