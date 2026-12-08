# Relational Database Engineering and Management

An order should either be recorded in full or leave the database unchanged. This PostgreSQL project uses a small inventory system to examine how schema changes, constraints, transactions and concurrent purchases affect that guarantee.

The customers, products and lookup workload are synthetic. The original SQL Server ALTER exercises remain in the notebook.

## Run locally

Requires Python 3.11 and Docker Compose.

```bash
docker compose up -d --wait
python -m pip install -r requirements.txt
python database.py
python benchmark.py
python -m pytest -q
python app.py
```

Open http://127.0.0.1:8000. The console is a local demonstration without production authentication. It must not be exposed to other hosts. The supplied database credentials are for this disposable local database only; use DATABASE_URL for a separate test database.

## Database design

Customers and products are separate from order headers and order lines. Prices are stored as exact numeric values and copied to order lines at purchase. The placement function supports single-product orders and rejects invalid quantities, duplicate request keys and insufficient stock.

The conditional stock update acquires the product row lock. The order, line and trigger-generated stock audit event are part of the same transaction. A failure rolls them back together. PostgreSQL sequences may leave gaps after rollback; gaps do not indicate lost orders.

## Schema evolution

- 001: initial relational tables and demonstration inventory.
- 002: add and backfill reorder thresholds, enforce constraints, widen price precision and add the stock audit trigger.
- 003: order placement function, indexes and reporting views.

The migration runner checks file hashes and holds an advisory transaction lock. It applies pending changes transactionally. Schema changes are additive or widening in this example; this is not a zero-downtime migration system.

## Verification

Tests cover migration preservation, transactional DDL failure, checksum detection, purchase commit and rollback, foreign keys, repeated request rejection, concurrent stock contention and actual index execution plans. The index benchmark uses a separate 60,000-row temporary relation, checks result equality and records seven EXPLAIN ANALYZE executions on each side of index creation.
