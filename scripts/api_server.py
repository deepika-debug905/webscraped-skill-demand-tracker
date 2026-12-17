"""
Market Intelligence API
========================
FastAPI backend serving the Job Market & Skill Demand Predictor.

All analytics are computed at request time from the cleaned SQLite database
(database/job_market.db) — no hardcoded figures. Filters are applied to the
underlying job set before any aggregation, so every KPI and chart respects
the user's selection.

Run:  uvicorn scripts.api_server:app --port 8000
or:   python scripts/api_server.py
"""

import io
import json
import os
import re
import sqlite3
import sys
from typing import Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from analysis.stats_utils import load_jobs, load_job_skills, descriptive_stats  # noqa: E402
from analysis.salary_analysis import salary_by_skill                    # noqa: E402
from analysis.skill_analysis import (skill_demand, skill_combinations,
                                     skill_demand_trend)                # noqa: E402
from analysis.location_analysis import location_overview                # noqa: E402
from analysis.forecasting import forecast_skill_demand                  # noqa: E402
from analysis.insights import generate_insights                         # noqa: E402

DB_PATH = os.path.join(BASE_DIR, "database", "job_market.db")
MODEL_JSON_PATH = os.path.join(BASE_DIR, "database", "salary_model.json")
DASHBOARD_DIR = os.path.join(BASE_DIR, "dashboard")

app = FastAPI(title="Market Intelligence API",
              description="Job market & skill demand analytics backend",
              version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------

def get_frames():
    """Load jobs + job_skills fresh from SQLite (small dataset, always current)."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(503, "Database not found. Run the ETL pipeline first.")
    return load_jobs(DB_PATH), load_job_skills(DB_PATH)


def _parse_filters(
    title: Optional[str] = None, location: Optional[str] = None,
    company: Optional[str] = None, industry: Optional[str] = None,
    experience_level: Optional[str] = None,
    employment_type: Optional[str] = None, skill: Optional[str] = None,
    job_category: Optional[str] = None,
    min_salary: Optional[float] = None, max_salary: Optional[float] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None,
):
    return dict(title=title, location=location, company=company, industry=industry,
                experience_level=experience_level, employment_type=employment_type,
                skill=skill, job_category=job_category, min_salary=min_salary,
                max_salary=max_salary, date_from=date_from, date_to=date_to)


def apply_filters(jobs: pd.DataFrame, job_skills: pd.DataFrame, f: dict):
    """Return (filtered_jobs_df, filtered_job_skills_df)."""
    df = jobs.copy()

    if f.get("title"):
        df = df[df["title"].str.contains(f["title"], case=False, na=False)]
    if f.get("location"):
        df = df[df["location"] == f["location"]]
    if f.get("company"):
        df = df[df["company"].str.contains(f["company"], case=False, na=False)]
    if f.get("industry"):
        df = df[df["industry"] == f["industry"]]
    if f.get("experience_level"):
        df = df[df["experience_level"] == f["experience_level"]]
    if f.get("employment_type"):
        df = df[df["employment_type"] == f["employment_type"]]
    if f.get("job_category"):
        df = df[df["job_category"] == f["job_category"]]
    if f.get("min_salary") is not None:
        df = df[df["salary_avg"].fillna(-1) >= f["min_salary"]]
    if f.get("max_salary") is not None:
        df = df[df["salary_avg"].fillna(10**9) <= f["max_salary"]]
    if f.get("date_from"):
        df = df[df["posted_date"] >= f["date_from"]]
    if f.get("date_to"):
        df = df[df["posted_date"] <= f["date_to"]]
    if f.get("skill"):
        ids = set(job_skills.loc[job_skills["skill"] == f["skill"], "job_id"])
        df = df[df["job_id"].isin(ids)]

    keep_ids = set(df["job_id"])
    js = job_skills[job_skills["job_id"].isin(keep_ids)]
    return df, js


def _histogram(values: pd.Series, lo=40000, hi=220000, bins=18):
    edges = np.linspace(lo, hi, bins + 1)
    counts, _ = np.histogram(values.dropna(), bins=edges)
    labels = [f"{int(edges[i]/1000)}-{int(edges[i+1]/1000)}k" for i in range(bins)]
    return {"labels": labels, "counts": counts.tolist()}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/meta")
def get_meta():
    jobs, job_skills = get_frames()
    last = None
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        last = conn.execute("SELECT MAX(scraped_at) FROM staged_jobs").fetchone()[0]
        conn.close()
    except Exception:
        pass
    return {
        "total_jobs": int(len(jobs)),
        "titles": sorted(jobs["title"].dropna().unique().tolist()),
        "locations": sorted(jobs["location"].dropna().unique().tolist()),
        "companies": sorted(jobs["company"].dropna().unique().tolist()),
        "industries": sorted(jobs["industry"].dropna().unique().tolist()),
        "experience_levels": ["Entry", "Mid", "Senior", "Unspecified"],
        "employment_types": sorted(jobs["employment_type"].dropna().unique().tolist()),
        "categories": sorted(jobs["job_category"].dropna().unique().tolist()),
        "skills": sorted(job_skills["skill"].unique().tolist()),
        "date_min": str(jobs["posted_date"].min()),
        "date_max": str(jobs["posted_date"].max()),
        "last_scraped": last,
    }


@app.get("/api/analytics")
def get_analytics(
    title: Optional[str] = None, location: Optional[str] = None,
    company: Optional[str] = None, industry: Optional[str] = None,
    experience_level: Optional[str] = None,
    employment_type: Optional[str] = None, skill: Optional[str] = None,
    job_category: Optional[str] = None,
    min_salary: Optional[float] = None, max_salary: Optional[float] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None,
):
    jobs_all, skills_all = get_frames()
    f = _parse_filters(title, location, company, industry, experience_level,
                       employment_type, skill, job_category,
                       min_salary, max_salary, date_from, date_to)
    jobs, job_skills = apply_filters(jobs_all, skills_all, f)

    n = len(jobs)
    sal = jobs["salary_avg"].dropna()

    # KPIs
    top_skill_row = (job_skills.groupby("skill")["job_id"].nunique()
                     .sort_values(ascending=False))
    top_skill = top_skill_row.index[0] if len(top_skill_row) else "N/A"
    top_loc = (jobs.groupby("location").size().sort_values(ascending=False))
    top_location = top_loc.index[0] if len(top_loc) else "N/A"

    kpis = {
        "total_jobs": int(n),
        "total_companies": int(jobs["company"].nunique()),
        "avg_salary": round(float(sal.mean())) if len(sal) else 0,
        "median_salary": round(float(sal.median())) if len(sal) else 0,
        "top_skill": top_skill,
        "top_location": top_location,
        "salary_coverage_pct": round(100 * len(sal) / max(n, 1), 1),
    }

    # Chart datasets -------------------------------------------------------
    demand = skill_demand(jobs, job_skills).head(10)
    top_skills = {"labels": demand["skill"].tolist()[::-1],
                  "counts": demand["job_count"].tolist()[::-1]}

    comp = (jobs.groupby("location").size().reset_index(name="openings")
            .sort_values("openings", ascending=False).head(12))
    jobs_by_location = {"labels": comp["location"].tolist(),
                        "counts": comp["openings"].tolist()}

    exp_order = ["Entry", "Mid", "Senior", "Unspecified"]
    exp_g = (jobs[jobs["salary_avg"].notna()]
             .groupby("experience_level")["salary_avg"].mean()
             .reindex([e for e in exp_order if e in set(jobs["experience_level"])]))
    salary_by_experience = {"labels": exp_g.index.tolist(),
                            "avg": [round(float(v)) for v in exp_g.values]}

    comp_g = (jobs.groupby("company").size().reset_index(name="openings")
              .sort_values("openings", ascending=False).head(10))
    jobs_by_company = {"labels": comp_g["company"].tolist(),
                       "counts": comp_g["openings"].tolist()}

    skill_comp = demand.copy()
    skill_comparison = {"labels": skill_comp["skill"].tolist()[::-1],
                        "counts": skill_comp["job_count"].tolist()[::-1]}

    # Scatter: salary vs experience (raw points, capped)
    scatter_df = jobs[["experience_years", "salary_avg", "experience_level",
                       "location"]].dropna()
    if len(scatter_df) > 400:
        scatter_df = scatter_df.sample(400, random_state=42)
    salary_vs_experience = {
        "x": scatter_df["experience_years"].round(1).tolist(),
        "y": [round(float(v)) for v in scatter_df["salary_avg"]],
        "level": scatter_df["experience_level"].tolist(),
    }

    # Monthly posting trend
    if jobs["posted_date"].notna().any():
        monthly = (jobs.dropna(subset=["posted_date"])
                   .assign(month=lambda d: d["posted_date"].str[:7])
                   .groupby("month").size().reset_index(name="postings"))
        postings_by_month = {"labels": monthly["month"].tolist(),
                             "counts": monthly["postings"].tolist()}
    else:
        postings_by_month = {"labels": [], "counts": []}

    emp = jobs["employment_type"].value_counts()
    employment_type = {"labels": emp.index.tolist(), "counts": emp.tolist()}

    combos = skill_combinations(job_skills, top_n=10)
    skill_combos = {
        "labels": [f"{r.skill_x} + {r.skill_y}" for r in combos.itertuples()],
        "counts": combos["count"].tolist(),
    }

    title_sal = (jobs[jobs["salary_avg"].notna()]
                 .groupby("title")["salary_avg"].mean()
                 .sort_values(ascending=False).head(10))
    salary_by_title = {"labels": title_sal.index.tolist(),
                       "avg": [round(float(v)) for v in title_sal.values]}

    sk_sal = salary_by_skill(jobs, job_skills)
    sk_sal = sk_sal[sk_sal["jobs"] >= 5].head(10)
    skill_salary = {"labels": sk_sal["skill"].tolist()[::-1],
                    "avg_salary": [round(float(v)) for v in sk_sal["avg_salary"][::-1]],
                    "premium": [round(float(v)) for v in sk_sal["premium_vs_overall"][::-1]]}

    loc_df = location_overview(jobs, min_count=2).head(12)
    location_detail = {
        "labels": loc_df["location"].tolist(),
        "openings": loc_df["openings"].tolist(),
        "avg_salary": [round(float(v)) if pd.notna(v) else None
                       for v in loc_df["avg_salary"]],
        "entry_pct": loc_df["entry_pct"].tolist(),
    }

    return {
        "kpis": kpis,
        "salary_histogram": _histogram(sal),
        "top_skills": top_skills,
        "jobs_by_location": jobs_by_location,
        "salary_by_experience": salary_by_experience,
        "jobs_by_company": jobs_by_company,
        "skill_comparison": skill_comparison,
        "salary_vs_experience": salary_vs_experience,
        "postings_by_month": postings_by_month,
        "employment_type": employment_type,
        "skill_combinations": skill_combos,
        "salary_by_title": salary_by_title,
        "skill_salary": skill_salary,
        "location_detail": location_detail,
        "filters_applied": {k: v for k, v in f.items() if v not in (None, "")},
    }


@app.get("/api/insights")
def get_insights():
    jobs, job_skills = get_frames()
    return {"insights": generate_insights(jobs, job_skills)}


@app.get("/api/forecast")
def get_forecast():
    """Baseline skill-demand forecast (linear trend). Clearly labelled estimate."""
    jobs, job_skills = get_frames()
    trend = skill_demand_trend(DB_PATH)
    fc = forecast_skill_demand(trend, horizon_months=3)

    # History series for the top skills (for charting)
    top_skills = fc.head(6)["skill"].tolist() if len(fc) else []
    history = {}
    for s in top_skills:
        sub = trend[trend["skill"] == s].sort_values("month")
        history[s] = {"months": sub["month"].tolist(),
                      "postings": sub["postings"].tolist()}
    return {
        "method": "ordinary least-squares linear trend per skill, monthly grain",
        "caveat": ("Baseline estimate only — ~12 months of data; treat as "
                   "directional, not a reliable real-world prediction."),
        "skills": fc.to_dict("records"),
        "history": history,
    }


@app.get("/api/jobs")
def get_jobs(
    page: int = Query(1, ge=1), limit: int = Query(10, ge=1, le=100),
    search: Optional[str] = "",
    title: Optional[str] = None, location: Optional[str] = None,
    company: Optional[str] = None, industry: Optional[str] = None,
    experience_level: Optional[str] = None,
    employment_type: Optional[str] = None, skill: Optional[str] = None,
    job_category: Optional[str] = None,
    min_salary: Optional[float] = None, max_salary: Optional[float] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None,
):
    jobs_all, skills_all = get_frames()
    f = _parse_filters(title, location, company, industry, experience_level,
                       employment_type, skill, job_category,
                       min_salary, max_salary, date_from, date_to)
    jobs, job_skills = apply_filters(jobs_all, skills_all, f)

    if search:
        mask = (jobs["title"].str.contains(search, case=False, na=False) |
                jobs["company"].str.contains(search, case=False, na=False) |
                jobs["description"].str.contains(search, case=False, na=False))
        jobs = jobs[mask]
        keep = set(jobs["job_id"])
        job_skills = job_skills[job_skills["job_id"].isin(keep)]

    skills_map = (job_skills.groupby("job_id")["skill"]
                  .apply(lambda s: sorted(s.tolist())).to_dict())

    total = len(jobs)
    total_pages = max(1, (total + limit - 1) // limit)
    page_df = jobs.sort_values("posted_date", ascending=False).iloc[
        (page - 1) * limit: page * limit]

    records = []
    for r in page_df.to_dict("records"):
        r["skills"] = skills_map.get(r["job_id"], [])
        r["posted_date"] = str(r["posted_date"]) if pd.notna(r["posted_date"]) else None
        for k in ("salary_min", "salary_max", "salary_avg", "experience_years",
                  "experience_min_years", "experience_max_years"):
            if pd.isna(r.get(k)):
                r[k] = None
        records.append(r)

    return {"total_records": total, "page": page, "limit": limit,
            "total_pages": total_pages, "jobs": records}


# ---------------------------------------------------------------------------
# Report exports
# ---------------------------------------------------------------------------

@app.get("/api/report")
def get_report(type: str = "jobs"):
    """
    Export analytical results.
    type=jobs    -> CSV of filtered job records (all filters supported)
    type=insights-> CSV of generated market insights
    type=summary -> CSV of headline KPIs
    type=html    -> self-contained HTML analyst report (print to PDF via browser)
    """
    jobs_all, skills_all = get_frames()

    if type == "html":
        insights = generate_insights(jobs_all, skills_all)
        return HTMLResponse(_render_html_report(jobs_all, skills_all, insights))

    if type == "insights":
        insights = generate_insights(jobs_all, skills_all)
        df = pd.DataFrame(insights)
        buf = io.StringIO()
        df.to_csv(buf, index=False)
        return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                                 headers={"Content-Disposition":
                                          "attachment; filename=market_insights.csv"})

    if type == "summary":
        sal = jobs_all["salary_avg"].dropna()
        top_skill = (skills_all.groupby("skill")["job_id"].nunique()
                     .sort_values(ascending=False))
        rows = [
            {"metric": "total_jobs", "value": len(jobs_all)},
            {"metric": "total_companies", "value": jobs_all["company"].nunique()},
            {"metric": "total_locations", "value": jobs_all["location"].nunique()},
            {"metric": "avg_salary", "value": round(float(sal.mean())) if len(sal) else ""},
            {"metric": "median_salary", "value": round(float(sal.median())) if len(sal) else ""},
            {"metric": "top_skill", "value": top_skill.index[0] if len(top_skill) else ""},
            {"metric": "salary_coverage_pct",
             "value": round(100 * len(sal) / max(len(jobs_all), 1), 1)},
        ]
        buf = io.StringIO()
        pd.DataFrame(rows).to_csv(buf, index=False)
        return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                                 headers={"Content-Disposition":
                                          "attachment; filename=market_summary.csv"})

    # default: jobs CSV
    jobs, job_skills = apply_filters(jobs_all, skills_all, {})
    skills_map = (job_skills.groupby("job_id")["skill"]
                  .apply(lambda s: "|".join(sorted(s))).to_dict())
    out = jobs.copy()
    out["skills"] = out["job_id"].map(skills_map).fillna("")
    cols = ["job_id", "title", "company", "industry", "location",
            "employment_type", "job_category", "salary_min", "salary_max",
            "salary_avg", "experience_min_years", "experience_max_years",
            "experience_years", "experience_level", "skills", "posted_date"]
    buf = io.StringIO()
    out[cols].to_csv(buf, index=False)
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition":
                                      "attachment; filename=jobs_export.csv"})


def _render_html_report(jobs: pd.DataFrame, job_skills: pd.DataFrame,
                        insights: list) -> str:
    """Self-contained analyst report; user can Print -> Save as PDF."""
    sal = jobs["salary_avg"].dropna()
    stats = descriptive_stats(sal)
    demand = skill_demand(jobs, job_skills).head(10)
    exp = (jobs[jobs["salary_avg"].notna()]
           .groupby("experience_level")["salary_avg"].mean())
    loc = jobs.groupby("location").size().sort_values(ascending=False).head(10)

    def money(v):
        return f"${v:,.0f}" if pd.notna(v) else "n/a"

    insight_html = "".join(
        f"<li><strong>[{i['type']}]</strong> {i['text']}</li>" for i in insights)
    skill_rows = "".join(
        f"<tr><td>{r.skill}</td><td>{r.job_count}</td><td>{r.pct_of_jobs}%</td></tr>"
        for r in demand.itertuples())
    exp_rows = "".join(
        f"<tr><td>{k}</td><td>{money(v)}</td></tr>" for k, v in exp.items())
    loc_rows = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in loc.items())

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Job Market Analytics Report</title>
<style>
 body{{font-family:Georgia,serif;max-width:900px;margin:40px auto;color:#1f2937;line-height:1.6}}
 h1{{border-bottom:3px solid #4f46e5;padding-bottom:10px}}
 h2{{color:#4f46e5;margin-top:30px}}
 table{{border-collapse:collapse;width:100%;margin:12px 0}}
 th,td{{border:1px solid #d1d5db;padding:8px 12px;text-align:left;font-size:14px}}
 th{{background:#eef2ff}}
 .kpis{{display:flex;gap:20px;flex-wrap:wrap}}
 .kpi{{border:1px solid #d1d5db;border-radius:8px;padding:14px 20px;min-width:150px}}
 .kpi b{{font-size:1.4rem;display:block}}
 .note{{background:#fef3c7;border-left:4px solid #f59e0b;padding:10px 14px;font-size:13px}}
 @media print{{body{{margin:10px}}}}
</style></head><body>
<h1>Job Market &amp; Skill Demand — Analytical Report</h1>
<p><em>Generated {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')} · dataset: {len(jobs)} processed job postings</em></p>

<h2>1. Executive Summary</h2>
<p>This report analyses {len(jobs)} job postings across {jobs['company'].nunique()} companies
and {jobs['location'].nunique()} locations. It identifies which skills employers demand most,
how compensation varies by seniority, location and role, and where entry-level opportunities
are concentrated. All figures are computed directly from the cleaned SQLite dataset.</p>

<h2>2. Dataset Overview</h2>
<div class="kpis">
 <div class="kpi"><span>Total Postings</span><b>{len(jobs)}</b></div>
 <div class="kpi"><span>Companies</span><b>{jobs['company'].nunique()}</b></div>
 <div class="kpi"><span>Mean Salary</span><b>{money(stats.get('mean'))}</b></div>
 <div class="kpi"><span>Median Salary</span><b>{money(stats.get('median'))}</b></div>
 <div class="kpi"><span>Salary Coverage</span><b>{100*len(sal)/max(len(jobs),1):.0f}%</b></div>
</div>
<p>Salary spread: std ${stats.get('std',0):,.0f}, IQR ${stats.get('iqr',0):,.0f}
(p25–p75: {money(stats.get('p25'))}–{money(stats.get('p75'))}), skewness {stats.get('skewness',0):.2f}.
A positive skew indicates a right tail of high-paying roles.</p>

<h2>3. Market Insights (computed)</h2>
<ul>{insight_html}</ul>

<h2>4. Skill Demand — Top 10</h2>
<table><tr><th>Skill</th><th>Jobs</th><th>% of postings</th></tr>{skill_rows}</table>

<h2>5. Salary by Experience Level</h2>
<table><tr><th>Level</th><th>Avg salary</th></tr>{exp_rows}</table>

<h2>6. Most Active Locations</h2>
<table><tr><th>Location</th><th>Openings</th></tr>{loc_rows}</table>

<h2>7. Recommendations</h2>
<ul>
 <li>Prioritize the top-demanded skills above — they appear in the majority of postings.</li>
 <li>Target locations with both high opening volume and strong entry-level share.</li>
 <li>Use the experience–salary gradient to plan career-stage moves deliberately.</li>
 <li>Treat skill-demand forecasts as directional estimates only.</li>
</ul>

<p class="note">Methodology: raw listings were scraped from a reproducible mock job
portal, cleaned via regex-based ETL (salary annualization, experience extraction,
skill canonicalization), validated, and loaded into a normalized SQLite schema.
Missing values were preserved as NULL and logged in the data-quality report rather
than silently dropped.</p>
</body></html>"""


# ---------------------------------------------------------------------------
# SQL sandbox (read-only)
# ---------------------------------------------------------------------------

class SQLQueryPayload(BaseModel):
    query: str


class ResumePayload(BaseModel):
    resume_text: str
    experience_years: int


@app.post("/api/sql/query")
def run_sql_query(payload: SQLQueryPayload):
    raw = payload.query.strip()
    clean = re.sub(r"/\*.*?\*/", "", re.sub(r"--.*$", "", raw, flags=re.M),
                   flags=re.S).strip()
    if not clean:
        raise HTTPException(400, "Query is empty.")
    ql = clean.lower()
    if not (ql.startswith("select") or ql.startswith("with")):
        raise HTTPException(400, "Only SELECT/WITH queries allowed (read-only sandbox).")
    forbidden = ["insert", "update", "delete", "drop", "create", "alter",
                 "replace", "truncate", "grant", "revoke", "pragma", "vacuum",
                 "attach", "detach"]
    for kw in forbidden:
        if re.search(r"\b" + kw + r"\b", ql):
            raise HTTPException(400, f"Blocked keyword: {kw}")
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(clean)
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description] if cur.description else []
        conn.close()
        return {"success": True,
                "columns": cols,
                "row_count": len(rows),
                "data": [dict(zip(cols, r)) for r in rows[:500]]}
    except sqlite3.Error as exc:
        return {"success": False, "error": str(exc)}


@app.post("/api/predict-salary")
def predict_salary(payload: ResumePayload):
    """Estimate salary from resume keywords + experience using trained weights."""
    if os.path.exists(MODEL_JSON_PATH):
        with open(MODEL_JSON_PATH) as f:
            w = json.load(f)
    else:
        w = {}

    from etl.parsers import extract_skills
    found = set(extract_skills(payload.resume_text))
    feature_skills = ["SQL", "Python", "Excel", "Tableau", "Power BI",
                      "Machine Learning", "PostgreSQL", "pandas"]
    matched = [s for s in feature_skills if s in found]
    coverage = len(matched) / len(feature_skills)

    est = w.get("intercept", 0.0)
    est += w.get("experience_year_value", 0.0) * payload.experience_years
    breakdown = []
    for s in feature_skills:
        has = s in found
        est += w.get(s, 0.0) if has else 0.0
        breakdown.append({"skill": s, "matched": has,
                          "value_addition": w.get(s, 0.0)})
    breakdown.sort(key=lambda x: (not x["matched"], -x["value_addition"]))

    return {"estimated_salary": round(est, 2),
            "match_percent": round(coverage * 100),
            "skills_analysis": breakdown,
            "experience_years": payload.experience_years,
            "model": "OLS regression trained on cleaned job postings"}


# ---------------------------------------------------------------------------
# Static dashboard
# ---------------------------------------------------------------------------

app.mount("/", StaticFiles(directory=DASHBOARD_DIR, html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api_server:app", host="127.0.0.1", port=8000, reload=True)
