"""Atomically load a complete batch and expose the last successful report."""
import sqlite3
from contextlib import closing


def load(db_path, batch_id, rows, timestamp):
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY, customer_id TEXT, product TEXT,
            quantity INTEGER, unit_price INTEGER, order_date TEXT,
            status TEXT, revenue INTEGER)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS report_state (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
            batch_id TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute("DELETE FROM orders")
        conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", rows)
        conn.execute("INSERT OR REPLACE INTO report_state VALUES (1,?,?)",
                     (batch_id, timestamp))


def read_report(db_path):
    if not db_path.exists():
        return {"batch_id": None, "updated_at": None, "row_count": 0, "revenue": 0}
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as conn:
        state = conn.execute("SELECT batch_id, updated_at FROM report_state").fetchone()
        count, revenue = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(revenue), 0) FROM orders").fetchone()
    return {"batch_id": state[0], "updated_at": state[1], "row_count": count,
            "revenue": revenue}
