from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import shutil
import threading

import psycopg
import pytest
from psycopg import sql

from database import connect, migrate, order, snapshot
from benchmark import measure


@pytest.fixture
def schema():
    name = "test_" + uuid4().hex
    migrate(name)
    try:
        yield name
    finally:
        with connect(name) as con:
            con.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def test_migration_preserves_rows():
    name = "test_" + uuid4().hex
    try:
        migrate(name, through="001")
        with connect(name) as con:
            before = list(con.execute("SELECT * FROM products ORDER BY product_id"))
        assert len(migrate(name)) == 3
        with connect(name) as con:
            after = list(con.execute("SELECT * FROM products ORDER BY product_id"))
            assert [{k:r[k] for k in before[0]} for r in after] == before
            assert all(r["reorder_point"] == 5 for r in after)
        assert len(migrate(name)) == 3
    finally:
        with connect(name) as con:
            con.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def test_failed_ddl_rolls_back_and_checksum_is_enforced(schema,tmp_path):
    shutil.copytree(Path(__file__).parent/"migrations",tmp_path/"m")
    folder = tmp_path/"m"
    (folder/"004_bad.sql").write_text("ALTER TABLE products ADD COLUMN temporary_probe text; SELECT missing_column FROM products;")
    with pytest.raises(psycopg.Error):
        migrate(schema,directory=folder)
    with connect(schema) as con:
        assert len(snapshot(con)["migrations"]) == 3
        assert not con.execute("SELECT 1 FROM information_schema.columns WHERE table_schema=%s AND column_name='temporary_probe'",(schema,)).fetchone()
    (folder/"001_initial.sql").write_text("-- modified")
    with pytest.raises(ValueError,match="checksum"):
        migrate(schema,directory=folder)


def test_successful_order_and_audit(schema):
    with connect(schema) as con:
        oid = order(con,1,1,3)
    with connect(schema) as con:
        s = snapshot(con)
        assert s["orders"][0]["order_id"] == oid
        assert s["orders"][0]["total"] == 96
        assert s["inventory"][0]["stock"] == 9
        assert s["events"][0]["old_stock"] == 12
        assert s["events"][0]["new_stock"] == 9


@pytest.mark.parametrize("customer,product,quantity",[(1,1,99),(1,1,0),(999,1,1),(1,999,1)])
def test_failed_order_is_atomic(schema,customer,product,quantity):
    with connect(schema) as con:
        before = snapshot(con)
    with pytest.raises(psycopg.Error):
        with connect(schema) as con:
            order(con,customer,product,quantity)
    with connect(schema) as con:
        assert snapshot(con) == before


def test_explicit_rollback(schema):
    with connect(schema) as con:
        before = snapshot(con)
        order(con,1,1,2)
        assert snapshot(con)["totals"]["orders"] == 1
        con.rollback()
        assert snapshot(con) == before


def test_duplicate_request_cannot_decrement_twice(schema):
    key = uuid4()
    with connect(schema) as con:
        order(con,1,1,2,key)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with connect(schema) as con:
            order(con,1,1,2,key)
    with connect(schema) as con:
        assert snapshot(con)["inventory"][0]["stock"] == 10
        assert snapshot(con)["totals"]["orders"] == 1


def test_concurrent_purchase_of_last_stock(schema):
    barrier = threading.Barrier(2)
    def attempt():
        try:
            with connect(schema) as con:
                con.execute("SET LOCAL lock_timeout='5s'")
                barrier.wait(timeout=5)
                order(con,1,2,6)
            return "committed"
        except psycopg.errors.RaiseException:
            return "rejected"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _:attempt(),range(2)))
    assert sorted(results) == ["committed","rejected"]
    with connect(schema) as con:
        s = snapshot(con)
        assert s["inventory"][1]["stock"] == 2
        assert s["totals"]["orders"] == s["totals"]["events"] == 1


def test_index_workload(schema):
    with connect(schema) as con:
        r = measure(con)
    assert r["matched"] == 30
    assert r["before"]["actual_rows"] == r["after"]["actual_rows"] == 30
    assert "Seq Scan" in r["before"]["nodes"]
    assert any("Index" in node for node in r["after"]["nodes"])

def test_price_snapshot_and_constraint(schema):
    with connect(schema) as con:
        order(con,1,1,2)
        con.execute("UPDATE products SET price=40 WHERE product_id=1")
        assert snapshot(con)["orders"][0]["total"] == 64
    with pytest.raises(psycopg.errors.CheckViolation):
        with connect(schema) as con:
            con.execute("UPDATE products SET stock=-1 WHERE product_id=1")
    with connect(schema) as con:
        assert snapshot(con)["inventory"][0]["stock"] == 10


def test_http_validation_and_duplicate(schema,monkeypatch):
    import app as server
    monkeypatch.setattr(server,"SCHEMA",schema)
    client=server.app.test_client()
    assert client.post("/api/orders",data="bad").status_code==415
    assert client.post("/api/orders",json={"customer":True,"product":1,"quantity":2}).status_code==400
    assert client.post("/api/orders",json={"customer":1,"product":1,"quantity":2},headers={"Origin":"https://other.example"}).status_code==403
    payload={"customer":1,"product":1,"quantity":2,"request_key":str(uuid4())}
    assert client.post("/api/orders",json=payload).status_code==201
    assert client.post("/api/orders",json=payload).status_code==409
    assert client.get("/api/state").get_json()["totals"]["orders"]==1
