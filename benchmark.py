"""Measure actual PostgreSQL plans on a separate deterministic lookup workload."""
import json
import statistics
from pathlib import Path
from database import connect


def measure(con):
    con.execute("""CREATE TEMP TABLE lookup_workload AS
      SELECT i AS order_id, (i % 2000)+1 AS customer_id,
      DATE '2024-01-01' + (i % 730)::integer AS order_date
      FROM generate_series(1,60000) AS t(i)""")
    con.execute("ANALYZE lookup_workload")
    statement = "SELECT order_id,order_date FROM lookup_workload WHERE customer_id=417 ORDER BY order_date DESC,order_id DESC"
    def plans():
        samples = []
        for _ in range(7):
            p = con.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement).fetchone()["QUERY PLAN"][0]
            samples.append(p)
        def nodes(plan):
            return [plan["Node Type"]] + [n for child in plan.get("Plans",[]) for n in nodes(child)]
        return {"median_ms": statistics.median(p["Execution Time"] for p in samples),
                "samples": 7, "nodes": nodes(samples[-1]["Plan"]),
                "actual_rows": samples[-1]["Plan"]["Actual Rows"],
                "plan": samples[-1]}
    rows_before = list(con.execute(statement))
    before = plans()
    con.execute("CREATE INDEX lookup_customer_date_idx ON lookup_workload(customer_id,order_date DESC,order_id DESC)")
    con.execute("ANALYZE lookup_workload")
    rows_after = list(con.execute(statement))
    after = plans()
    assert rows_before == rows_after
    con.execute("DROP TABLE lookup_workload")
    return {"rows":60000,"matched":len(rows_before),"before":before,"after":after,
            "engine":con.execute("SHOW server_version").fetchone()["server_version"]}


if __name__ == "__main__":
    with connect() as con:
        result = measure(con)
    path = Path("results")
    path.mkdir(exist_ok=True)
    (path/"benchmark.json").write_text(json.dumps(result,indent=2))
    print("BENCHMARK",json.dumps(result))
