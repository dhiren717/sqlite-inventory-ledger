#!/usr/bin/env python3
"""SQLite inventory and sales ledger."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
from typing import Iterable

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class LedgerError(Exception):
    pass


class Ledger:
    def __init__(self, database: str) -> None:
        self.database = str(database)
        self.connection = sqlite3.connect(self.database)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")

    def close(self) -> None:
        self.connection.close()

    def initialize(self) -> None:
        self.connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.connection.commit()

    def add_product(
        self,
        sku: str,
        name: str,
        price: float,
        stock: int = 0,
        reorder_level: int = 0,
    ) -> int:
        if stock < 0 or reorder_level < 0:
            raise LedgerError("Stock and reorder level cannot be negative")
        cents = round(price * 100)
        if cents < 0:
            raise LedgerError("Price cannot be negative")

        with self.connection:
            existing = self.connection.execute(
                "SELECT id FROM products WHERE sku = ?", (sku.upper(),)
            ).fetchone()
            if existing:
                cursor = self.connection.execute(
                    """UPDATE products
                       SET name = ?, price_cents = ?, reorder_level = ?,
                           updated_at = CURRENT_TIMESTAMP
                       WHERE id = ?""",
                    (name, cents, reorder_level, existing["id"]),
                )
                return existing["id"]

            cursor = self.connection.execute(
                """INSERT INTO products
                   (sku, name, price_cents, stock_quantity, reorder_level)
                   VALUES (?, ?, ?, ?, ?)""",
                (sku.upper(), name, cents, stock, reorder_level),
            )
            product_id = cursor.lastrowid
            if stock:
                self.connection.execute(
                    """INSERT INTO stock_movements
                       (product_id, quantity_change, reason)
                       VALUES (?, ?, 'opening stock')""",
                    (product_id, stock),
                )
            return product_id

    def add_stock(self, sku: str, quantity: int, reason: str = "stock received") -> None:
        if quantity <= 0:
            raise LedgerError("Quantity must be greater than zero")
        with self.connection:
            product = self.connection.execute(
                "SELECT id FROM products WHERE sku = ?", (sku.upper(),)
            ).fetchone()
            if not product:
                raise LedgerError(f"Unknown product: {sku}")
            self.connection.execute(
                "UPDATE products SET stock_quantity = stock_quantity + ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (quantity, product["id"]),
            )
            self.connection.execute(
                """INSERT INTO stock_movements
                   (product_id, quantity_change, reason)
                   VALUES (?, ?, ?)""",
                (product["id"], quantity, reason),
            )

    def add_customer(self, name: str, email: str | None = None, phone: str | None = None) -> int:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    "INSERT INTO customers (name, email, phone) VALUES (?, ?, ?)",
                    (name, email, phone),
                )
                return cursor.lastrowid
        except sqlite3.IntegrityError as exc:
            raise LedgerError(f"Could not add customer: {exc}") from exc

    def record_sale(self, customer_id: int, items: Iterable[tuple[str, int]]) -> int:
        item_list = list(items)
        if not item_list:
            raise LedgerError("A sale requires at least one item")

        with self.connection:
            customer = self.connection.execute(
                "SELECT id FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if not customer:
                raise LedgerError(f"Unknown customer: {customer_id}")

            normalized: dict[str, int] = {}
            for sku, quantity in item_list:
                if quantity <= 0:
                    raise LedgerError("Item quantity must be greater than zero")
                normalized[sku.upper()] = normalized.get(sku.upper(), 0) + quantity

            prepared = []
            for sku, quantity in normalized.items():
                product = self.connection.execute(
                    "SELECT id, name, price_cents, stock_quantity FROM products WHERE sku = ?",
                    (sku,),
                ).fetchone()
                if not product:
                    raise LedgerError(f"Unknown product: {sku}")
                if product["stock_quantity"] < quantity:
                    raise LedgerError(
                        f"Insufficient stock for {sku}: requested {quantity}, "
                        f"available {product['stock_quantity']}"
                    )
                prepared.append((product, quantity))

            cursor = self.connection.execute(
                "INSERT INTO sales (customer_id) VALUES (?)", (customer_id,)
            )
            sale_id = cursor.lastrowid

            for product, quantity in prepared:
                self.connection.execute(
                    """INSERT INTO sale_items
                       (sale_id, product_id, quantity, unit_price_cents)
                       VALUES (?, ?, ?, ?)""",
                    (sale_id, product["id"], quantity, product["price_cents"]),
                )
                self.connection.execute(
                    "UPDATE products SET stock_quantity = stock_quantity - ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (quantity, product["id"]),
                )
                self.connection.execute(
                    """INSERT INTO stock_movements
                       (product_id, quantity_change, reason, reference_id)
                       VALUES (?, ?, 'sale', ?)""",
                    (product["id"], -quantity, sale_id),
                )
            return sale_id

    def list_products(self) -> list[sqlite3.Row]:
        return self.connection.execute(
            """SELECT sku, name, price_cents, stock_quantity, reorder_level
               FROM products ORDER BY name"""
        ).fetchall()

    def list_low_stock(self) -> list[sqlite3.Row]:
        return self.connection.execute(
            """SELECT sku, name, stock_quantity, reorder_level
               FROM products
               WHERE stock_quantity <= reorder_level
               ORDER BY stock_quantity, name"""
        ).fetchall()

    def summary(self) -> sqlite3.Row:
        return self.connection.execute(
            """SELECT
                   (SELECT COUNT(*) FROM products) AS product_count,
                   (SELECT COUNT(*) FROM customers) AS customer_count,
                   (SELECT COUNT(*) FROM sales WHERE status = 'completed') AS sale_count,
                   (SELECT COALESCE(SUM(quantity * unit_price_cents), 0)
                    FROM sale_items si JOIN sales s ON s.id = si.sale_id
                    WHERE s.status = 'completed') AS sales_cents,
                   (SELECT COALESCE(SUM(stock_quantity), 0) FROM products) AS units_in_stock"""
        ).fetchone()

    def seed_demo(self) -> None:
        self.add_customer("Northwind Market", "orders@northwind.example")
        self.add_customer("Harbor Supply", "sales@harbor.example")
        self.add_product("LAPTOP-001", "14-inch Laptop", 899.99, 12, 3)
        self.add_product("MONITOR-001", "27-inch Monitor", 249.50, 8, 2)
        self.add_product("CABLE-USB-C", "USB-C Cable", 14.99, 40, 10)
        self.record_sale(1, [("LAPTOP-001", 2), ("CABLE-USB-C", 5)])


def money(cents: int) -> str:
    return f"${cents / 100:.2f}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage a SQLite inventory ledger")
    parser.add_argument("--database", default="inventory.db", help="SQLite database path")
    sub = parser.add_subparsers(dest="command", required=True)

    init_command = sub.add_parser("init", help="Create database tables")
    init_command.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    demo_command = sub.add_parser("demo", help="Create tables and add demonstration data")
    demo_command.add_argument("--database", dest="database", default=argparse.SUPPRESS)

    product = sub.add_parser("product-add", help="Add or update a product")
    product.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    product.add_argument("--sku", required=True)
    product.add_argument("--name", required=True)
    product.add_argument("--price", required=True, type=float)
    product.add_argument("--stock", type=int, default=0)
    product.add_argument("--reorder-level", type=int, default=0)

    product_list = sub.add_parser("product-list", help="List products")
    product_list.add_argument("--database", dest="database", default=argparse.SUPPRESS)

    stock = sub.add_parser("stock-add", help="Increase product stock")
    stock.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    stock.add_argument("--sku", required=True)
    stock.add_argument("--quantity", required=True, type=int)
    stock.add_argument("--reason", default="stock received")

    customer = sub.add_parser("customer-add", help="Add a customer")
    customer.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    customer.add_argument("--name", required=True)
    customer.add_argument("--email")
    customer.add_argument("--phone")

    sale = sub.add_parser("sale", help="Record a completed sale")
    sale.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    sale.add_argument("--customer", required=True, type=int)
    sale.add_argument("--item", required=True, action="append", help="SKU:QUANTITY, for example LAPTOP-001:2")

    low_stock = sub.add_parser("low-stock", help="List products at their reorder level")
    low_stock.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    summary = sub.add_parser("summary", help="Show business totals")
    summary.add_argument("--database", dest="database", default=argparse.SUPPRESS)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    ledger = Ledger(args.database)
    try:
        if args.command != "init" and args.command != "demo":
            ledger.initialize()

        if args.command == "init":
            ledger.initialize()
            print(f"Initialized {args.database}")
        elif args.command == "demo":
            ledger.initialize()
            ledger.seed_demo()
            print(f"Demo data created in {args.database}")
        elif args.command == "product-add":
            ledger.add_product(args.sku, args.name, args.price, args.stock, args.reorder_level)
            print(f"Saved product {args.sku.upper()}")
        elif args.command == "product-list":
            for row in ledger.list_products():
                print(f"{row['sku']} | {row['name']} | {money(row['price_cents'])} | stock {row['stock_quantity']} | reorder {row['reorder_level']}")
        elif args.command == "stock-add":
            ledger.add_stock(args.sku, args.quantity, args.reason)
            print(f"Added {args.quantity} units to {args.sku.upper()}")
        elif args.command == "customer-add":
            customer_id = ledger.add_customer(args.name, args.email, args.phone)
            print(f"Created customer {customer_id}: {args.name}")
        elif args.command == "sale":
            items = []
            for value in args.item:
                sku, separator, quantity = value.rpartition(":")
                if not separator:
                    raise LedgerError("Items must use the SKU:QUANTITY format")
                items.append((sku, int(quantity)))
            sale_id = ledger.record_sale(args.customer, items)
            print(f"Recorded sale {sale_id}")
        elif args.command == "low-stock":
            rows = ledger.list_low_stock()
            if not rows:
                print("No low-stock products")
            for row in rows:
                print(f"{row['sku']} | {row['name']} | stock {row['stock_quantity']} | reorder {row['reorder_level']}")
        elif args.command == "summary":
            row = ledger.summary()
            print(f"Products: {row['product_count']}")
            print(f"Customers: {row['customer_count']}")
            print(f"Completed sales: {row['sale_count']}")
            print(f"Sales value: {money(row['sales_cents'])}")
            print(f"Units in stock: {row['units_in_stock']}")
    except (LedgerError, sqlite3.Error, ValueError) as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        ledger.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
