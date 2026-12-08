"""Local-only demonstration server. Do not deploy as a production administration tool."""
import json
import os
from pathlib import Path
from uuid import UUID, uuid4
from flask import Flask, jsonify, request, render_template
import psycopg

from database import connect, order, snapshot

app = Flask(__name__)
SCHEMA = os.environ.get("DEMO_SCHEMA","engineering")
ROOT = Path(__file__).resolve().parent
app.config["MAX_CONTENT_LENGTH"] = 4096


@app.get("/")
def index():
    return render_template("console.html")


@app.get("/api/state")
def state():
    with connect(SCHEMA) as con:
        con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = snapshot(con)
    path = ROOT/"results/benchmark.json"
    data["benchmark"] = json.loads(path.read_text()) if path.exists() else None
    return jsonify(data)


@app.post("/api/orders")
def place():
    # JSON only; the local app has no cross-origin access or authentication.
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    origin = request.headers.get("Origin")
    if origin and origin != request.host_url.rstrip("/"):
        return jsonify(error="Origin not permitted"), 403
    data = request.get_json(silent=True)
    if not isinstance(data,dict):
        return jsonify(error="Invalid JSON object"), 400
    try:
        customer, product, quantity = (data[k] for k in ("customer","product","quantity"))
        if any(type(v) is not int or v<1 or v>2147483647 for v in (customer,product,quantity)):
            raise ValueError()
        key = UUID(data["request_key"]) if "request_key" in data else uuid4()
    except (ValueError,KeyError,TypeError,AttributeError):
        return jsonify(error="Provide positive integer IDs and quantity"), 400
    try:
        with connect(SCHEMA) as con:
            oid = order(con,customer,product,quantity,key)
            if data.get("rollback") is True:
                con.rollback()
                return jsonify(status="rolled back",message="Order and stock change rolled back. No rows persisted.")
        return jsonify(status="committed",order_id=oid), 201
    except psycopg.errors.UniqueViolation:
        return jsonify(error="Duplicate request. No additional stock was deducted."), 409
    except psycopg.errors.ForeignKeyViolation:
        return jsonify(error="Customer does not exist. Transaction rolled back."), 409
    except psycopg.errors.RaiseException:
        return jsonify(error="Product missing or insufficient stock. Transaction rolled back."), 409
    except psycopg.Error:
        return jsonify(error="Database operation failed. Transaction rolled back."), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1",port=8000,debug=False)
