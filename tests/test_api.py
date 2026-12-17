"""Integration tests for the FastAPI backend (in-process TestClient)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from scripts.api_server import app

DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  "database", "job_market.db")

pytestmark = pytest.mark.skipif(not os.path.exists(DB),
                                reason="database not built yet")

client = TestClient(app)


def test_meta():
    r = client.get("/api/meta")
    assert r.status_code == 200
    d = r.json()
    for key in ("titles", "locations", "companies", "skills", "industries"):
        assert isinstance(d[key], list) and len(d[key]) > 0


def test_analytics_shape():
    r = client.get("/api/analytics")
    assert r.status_code == 200
    d = r.json()
    assert d["kpis"]["total_jobs"] > 0
    for key in ("top_skills", "jobs_by_location", "salary_histogram",
                "salary_by_experience", "employment_type", "skill_combinations",
                "postings_by_month", "salary_vs_experience"):
        assert key in d, key


def test_analytics_filters():
    r = client.get("/api/analytics", params={"experience_level": "Senior"})
    d = r.json()
    assert d["kpis"]["total_jobs"] < 240  # subset of full dataset
    assert d["filters_applied"]["experience_level"] == "Senior"


def test_analytics_skill_filter():
    r = client.get("/api/analytics", params={"skill": "SQL"})
    d = r.json()
    assert d["kpis"]["total_jobs"] > 0
    assert d["kpis"]["top_skill"] == "SQL"


def test_insights():
    r = client.get("/api/insights")
    assert r.status_code == 200
    ins = r.json()["insights"]
    assert len(ins) >= 5
    assert all("text" in i and "type" in i for i in ins)


def test_forecast():
    r = client.get("/api/forecast")
    assert r.status_code == 200
    d = r.json()
    assert "caveat" in d and "skills" in d
    assert any(s["skill"] for s in d["skills"])


def test_jobs_pagination():
    r = client.get("/api/jobs", params={"page": 1, "limit": 5})
    d = r.json()
    assert len(d["jobs"]) == 5
    assert all("skills" in j for j in d["jobs"])


def test_jobs_skill_filter():
    r = client.get("/api/jobs", params={"skill": "Python", "limit": 50})
    d = r.json()
    assert all("Python" in j["skills"] for j in d["jobs"])


def test_sql_sandbox_allows_select():
    r = client.post("/api/sql/query", json={
        "query": "SELECT COUNT(*) AS c FROM jobs"})
    assert r.status_code == 200
    assert r.json()["success"] is True


@pytest.mark.parametrize("bad", [
    "DELETE FROM jobs",
    "DROP TABLE jobs",
    "UPDATE jobs SET salary_avg=1",
    "SELECT * FROM jobs; DROP TABLE jobs",
])
def test_sql_sandbox_blocks_writes(bad):
    r = client.post("/api/sql/query", json={"query": bad})
    assert r.status_code == 400 or r.json().get("success") is False


def test_predict_salary():
    r = client.post("/api/predict-salary", json={
        "resume_text": "Analyst with SQL, Python and Excel experience",
        "experience_years": 3})
    assert r.status_code == 200
    d = r.json()
    assert d["estimated_salary"] > 0
    assert d["match_percent"] > 0


def test_report_exports():
    for t in ("jobs", "summary", "insights"):
        r = client.get("/api/report", params={"type": t})
        assert r.status_code == 200, t
        assert "csv" in r.headers.get("content-type", "") or t == "insights"
    r = client.get("/api/report", params={"type": "html"})
    assert r.status_code == 200 and "Job Market" in r.text
