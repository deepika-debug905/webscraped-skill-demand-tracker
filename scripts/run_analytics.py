"""
SQL Analytics Runner
====================
Executes every query in database/analytics.sql and exports each result set
to data/reports/sql/<query_id>_<slug>.csv, plus a consolidated summary.

Run:  python scripts/run_analytics.py
"""

import csv
import os
import re
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "database", "job_market.db")
SQL_PATH = os.path.join(BASE_DIR, "database", "analytics.sql")
OUT_DIR = os.path.join(BASE_DIR, "data", "reports", "sql")


def load_queries(path: str):
    """Parse analytics.sql into [(query_id, title, sql), ...]."""
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    # Split on marker lines: -- @q01_name | Title
    parts = re.split(r"(?m)^-- @(\S+)\s*\|\s*(.+)$", text)
    queries = []
    # parts[0] is preamble; then triples of (id, title, body)
    for i in range(1, len(parts) - 2, 3):
        qid, title, body = parts[i], parts[i + 1], parts[i + 2]
        # keep only up to the terminating semicolon
        sql = body.split(";")[0].strip()
        if sql:
            queries.append((qid, title.strip(), sql))
    return queries


def slugify(title: str) -> str:
    # Keep it short: first 5 meaningful words of the business question
    words = [w for w in re.findall(r"[a-z0-9]+", title.lower())][:5]
    return "_".join(words)


def main():
    if not os.path.exists(DB_PATH):
        print(f"[Analytics] Database not found at {DB_PATH}. Run the pipeline first.")
        sys.exit(1)
    os.makedirs(OUT_DIR, exist_ok=True)
    queries = load_queries(SQL_PATH)
    print(f"[Analytics] Loaded {len(queries)} queries from analytics.sql")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    summary = []

    for qid, title, sql in queries:
        try:
            cur = conn.execute(sql)
            rows = [dict(r) for r in cur.fetchall()]
            cols = [d[0] for d in cur.description] if cur.description else []
        except sqlite3.Error as exc:
            print(f"  [FAIL] {qid}: {exc}")
            summary.append({"query": qid, "title": title, "rows": -1, "error": str(exc)})
            continue

        fname = f"{qid}_{slugify(title)}.csv"
        with open(os.path.join(OUT_DIR, fname), "w", newline="", encoding="utf-8") as f:
            if cols:
                w = csv.DictWriter(f, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
        summary.append({"query": qid, "title": title, "rows": len(rows),
                        "file": fname})
        print(f"  [OK]   {qid}: {len(rows)} rows -> {fname}")

    conn.close()
    print(f"[Analytics] Results exported to {OUT_DIR}")
    return summary


if __name__ == "__main__":
    main()
