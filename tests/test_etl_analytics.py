"""Tests for the ETL pipeline transform layer and SQL analytics runner."""

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.pipeline import transform_row, _row_hash
from scripts.run_analytics import load_queries

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(BASE, "database", "job_market.db")
SQL = os.path.join(BASE, "database", "analytics.sql")


def _staged_row(**over):
    row = {
        "id": 1, "title": "Data Analyst", "company": "Acme (Industry: Tech)",
        "location": "New York", "employment_type": "Full-time",
        "posted_date": "2026-01-15", "job_category": "Data Analytics",
        "experience_text": "3 years of experience required.",
        "salary_raw": "$80,000 - $110,000 per year",
        "description_raw": "We need SQL and Python skills. 3 years experience.",
    }
    row.update(over)
    return row


def test_transform_row_full():
    c = transform_row(_staged_row())
    assert c["company"] == "Acme" and c["industry"] == "Tech"
    assert c["location"] == "New York, NY"
    assert c["title"] == "Data Analyst"
    assert c["employment_type"] == "Full-time"
    assert c["salary_avg"] == 95000
    assert c["experience_years"] == 3 and c["experience_level"] == "Mid"
    assert "SQL" in c["skills"] and "Python" in c["skills"]
    assert c["posted_date"] == "2026-01-15"


def test_transform_row_missing_fields():
    c = transform_row(_staged_row(salary_raw="", location="",
                                  experience_text="", posted_date="garbage"))
    assert c["salary_status"] == "missing"
    assert c["location"] == "Unknown"
    assert c["posted_date"] is None


def test_row_hash_dedupes():
    a = _staged_row(id=1)
    b = _staged_row(id=2)  # same content, different id
    assert _row_hash(a) == _row_hash(b)
    assert _row_hash(a) != _row_hash(_staged_row(title="Engineer"))


# --- SQL analytics pack ----------------------------------------------------

def test_analytics_sql_parses():
    queries = load_queries(SQL)
    assert len(queries) >= 12
    ids = [q[0] for q in queries]
    assert len(ids) == len(set(ids)), "duplicate query ids"
    for qid, title, sql in queries:
        assert sql.upper().startswith(("SELECT", "WITH")), f"{qid} not a SELECT"


@pytest.mark.skipif(not os.path.exists(DB), reason="database not built yet")
def test_analytics_queries_execute():
    queries = load_queries(SQL)
    conn = sqlite3.connect(DB)
    for qid, title, sql in queries:
        cur = conn.execute(sql)
        rows = cur.fetchall()
        assert cur.description is not None, f"{qid} returned no columns"
        # every query must produce at least the header; row count may be 0
        assert isinstance(rows, list)
    conn.close()


@pytest.mark.skipif(not os.path.exists(DB), reason="database not built yet")
def test_schema_integrity():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_key_check")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert violations == []
    # uniqueness: no duplicate job titles+company+posted_date triples beyond constraint
    dup = conn.execute("""
        SELECT company_id, title, location_id, posted_date, description, COUNT(*) c
        FROM jobs GROUP BY 1,2,3,4,5 HAVING c > 1""").fetchall()
    assert dup == []
    conn.close()
