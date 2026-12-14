# SQLite Inventory Ledger

A professional, dependency-free Python CLI for managing products, stock movements, customers, and sales using SQLite.

## Features

- Relational SQLite schema with foreign keys and indexes
- Atomic stock adjustments and sales transactions
- Low-stock reporting and sales summaries
- Transaction-level validation for insufficient stock
- Automatic stock movement history
- Small standard-library test suite

## Requirements

- Python 3.10+

## Quick start

```bash
python ledger.py init --database inventory.db
python ledger.py product-add --database inventory.db --sku LAPTOP-001 --name "Laptop" --price 899.99 --stock 10
python ledger.py customer-add --database inventory.db --name "Acme Store" --email "orders@example.com"
python ledger.py sale --database inventory.db --customer 1 --item LAPTOP-001:2
python ledger.py summary --database inventory.db
```

A demo database can be created with:

```bash
python ledger.py demo --database demo.db
python ledger.py summary --database demo.db
```

## Commands

- `init` - create or upgrade the database
- `demo` - seed a demonstration dataset
- `product-add` - add or update a product
- `product-list` - list products
- `stock-add` - receive inventory
- `customer-add` - add a customer
- `sale` - record a sale atomically
- `low-stock` - show products at or below their reorder level
- `summary` - show database totals and sales value

Run `python ledger.py --help` for all options.

## Development

```bash
python -m unittest discover -s tests -v
```

The database is created in WAL mode and enables SQLite foreign-key enforcement. No third-party runtime dependencies are required.
