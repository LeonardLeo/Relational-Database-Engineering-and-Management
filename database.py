"""Versioned PostgreSQL migrations and transactional operations for a local demonstration."""
import argparse
import hashlib
import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
DEFAULT_DSN = "postgresql://demo:demo-local-only@127.0.0.1:5432/engineering"


def connect(schema="engineering"):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
        raise ValueError("Invalid schema")
    con = psycopg.connect(os.environ.get("DATABASE_URL", DEFAULT_DSN), row_factory=dict_row)
    con.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
    con.commit()
    return con


def migrate(schema="engineering", through=None, directory=None):
    paths = sorted((directory or ROOT / "migrations").glob("*.sql"))
    with connect(schema) as con:
        # Serialise migrations across clients in the same database.
        con.execute("SELECT pg_advisory_xact_lock(937021)")
        con.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        con.execute("""CREATE TABLE IF NOT EXISTS schema_migrations(
            version text PRIMARY KEY, checksum text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        existing = {r["version"]: r["checksum"] for r in con.execute("SELECT version,checksum FROM schema_migrations")}
        known = {p.name for p in paths}
        if set(existing) - known:
            raise ValueError("Applied migration is missing")
        for path in paths:
            if through and path.name[:3] > through:
                continue
            content = path.read_bytes()
            checksum = hashlib.sha256(content).hexdigest()
            if path.name in existing:
                if existing[path.name] != checksum:
                    raise ValueError("Migration checksum mismatch: " + path.name)
                continue
            con.execute(content.decode("utf-8"))
            con.execute("INSERT INTO schema_migrations(version,checksum) VALUES (%s,%s)", (path.name,checksum))
        return list(con.execute("SELECT * FROM schema_migrations ORDER BY version"))


def order(con, customer, product, quantity, request_key=None):
    return con.execute("SELECT place_order(%s,%s,%s,%s) AS order_id",
                       (customer,product,quantity,request_key or uuid4())).fetchone()["order_id"]


def snapshot(con):
    return {
        "health": con.execute("SELECT current_setting('server_version') AS version, current_schema() AS schema, (SELECT count(*) FROM products WHERE stock<0) AS invalid_stock").fetchone(),
        "inventory": list(con.execute("SELECT * FROM inventory_status ORDER BY product_id")),
        "orders": list(con.execute("SELECT * FROM order_summary ORDER BY order_id DESC LIMIT 30")),
        "events": list(con.execute("""SELECT e.event_id,p.sku,e.old_stock,e.new_stock,e.changed_at
          FROM stock_events e JOIN products p USING(product_id) ORDER BY event_id DESC LIMIT 30""")),
        "migrations": list(con.execute("SELECT * FROM schema_migrations ORDER BY version")),
        "customers": list(con.execute("SELECT customer_id,name FROM customers ORDER BY customer_id")),
        "totals": con.execute("""SELECT (SELECT count(*) FROM orders) AS orders,
          (SELECT coalesce(sum(stock),0) FROM products) AS stock,
          (SELECT count(*) FROM stock_events) AS events,
          (SELECT coalesce(sum(quantity*unit_price),0) FROM order_lines) AS revenue""").fetchone(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", default="engineering")
    args = parser.parse_args()
    for row in migrate(args.schema):
        print(row["version"], row["checksum"])
