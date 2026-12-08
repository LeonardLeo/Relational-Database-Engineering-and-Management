# Relational Database Engineering and Management

An order should either be recorded in full or leave the database unchanged. Argos Adventurers is a small inventory system built in PostgreSQL to demonstrate that principle through database constraints, transactional schema changes and concurrent purchases.

![Inventory console after a committed purchase](docs/screenshots/desktop-inventory.jpg)

The console connects to a local PostgreSQL database. A purchase of two £32 desk lamps reduces available stock from 12 to 10, records an order worth £64 and produces one stock movement event. The customers, products and benchmark data are synthetic.

## Transaction behaviour

The order placement function creates the order, conditionally deducts stock and inserts the order line within the same transaction. An update trigger records the stock change. The stock update obtains a row lock; under concurrent purchases, the condition is checked again before the update proceeds.

| Scenario | Verified outcome |
| --- | --- |
| Valid purchase | Order, line, stock deduction and audit event committed |
| Insufficient stock | No changes persisted |
| Explicit rollback | No changes persisted |
| Duplicate request UUID | Second request rejected |
| Concurrent purchases of six units from eight available | One succeeds; one is rejected; two units remain |
| Product price changes after purchase | Original order-line price retained |

[Rollback demonstration](docs/screenshots/desktop-rollback.jpg) · [Rejected purchase](docs/screenshots/desktop-rejected.jpg)

![Stock movement audit and transaction lifecycle](docs/screenshots/desktop-audit.jpg)

The order function supports single-product purchases. Prices use exact PostgreSQL numeric values, and the stored line price remains independent of subsequent product price changes. Sequence gaps can occur after rollback; these are expected.

## Database structure

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_LINES : contains
    PRODUCTS ||--o{ ORDER_LINES : purchased
    PRODUCTS ||--o{ STOCK_EVENTS : records
```

Primary keys, foreign keys, uniqueness and check constraints enforce data integrity. The reporting views expose inventory status and order summaries.

## Schema migrations

![Migration ledger and schema evolution](docs/screenshots/desktop-schema.jpg)

| Migration | Change |
| --- | --- |
| [001](migrations/001_initial.sql) | Create relational tables and demonstration inventory |
| [002](migrations/002_safe_evolution.sql) | Backfill reorder thresholds, enforce constraints, widen monetary precision and introduce stock auditing |
| [003](migrations/003_transactions.sql) | Add the transaction function, indexes and reporting views |

The runner stores SHA-256 checksums of applied migrations and serialises migration execution with a transaction-level advisory lock. Tests verify that existing records survive the upgrade, a failed migration leaves no partial schema change, and a modified applied file is rejected. The example does not claim zero-downtime schema changes.

## Index performance

![Measured execution plans before and after indexing](docs/screenshots/desktop-plans.jpg)

A separate temporary table contains 60,000 generated lookup records. The same customer lookup and sort were executed before and after creation of a composite index, with seven measurements per condition on PostgreSQL 16.16.

| Metric | Before index | After index |
| --- | ---: | ---: |
| Median execution time | 2.372 ms | 0.030 ms |
| Local buffer hits (last measured plan) | 384 | 32 |
| Rows returned | 30 | 30 |
| Plan | Sort / Seq Scan | Sort / Bitmap Heap Scan / Bitmap Index Scan |

Result equality was checked. The sort remains in the indexed plan. The timings exclude client-side result transfer and describe this workload and execution environment only; index maintenance costs were not measured.

[Full measured execution plans](docs/benchmark.json)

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

Open http://127.0.0.1:8000. Use a disposable local database. The console is intentionally unauthenticated and binds to localhost; do not expose it to other hosts. Set DATABASE_URL if using a separate demonstration PostgreSQL instance.

The original [SQL Server ALTER notebook](Working%20with%20the%20ALTER%20DDL%20Command.ipynb) is retained alongside the executable PostgreSQL implementation.

## Validation

Thirteen database and HTTP tests cover transaction integrity, concurrent stock contention, migration preservation, checksum enforcement, constraint violations, price history, request validation and execution-plan comparison. Browser tests exercise successful, rejected and rolled-back purchases and all four console views at desktop and mobile widths.

[Verified PostgreSQL and browser execution](https://github.com/LeonardLeo/Relational-Database-Engineering-and-Management/actions/runs/48029978092)
