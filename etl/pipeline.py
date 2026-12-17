"""
ETL Pipeline
============
Raw staged_jobs -> quality assessment -> dedupe -> parse/normalize ->
validate -> load into normalized SQLite tables -> cleaned CSV export ->
post-clean quality report.

Run:  python -m etl.pipeline
"""

import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.parsers import (parse_company_info, normalize_location, normalize_title,
                         normalize_employment_type, parse_salary, parse_experience,
                         extract_skills)
from etl.quality import assess_raw, assess_clean

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "database", "job_market.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
PROCESSED_DIR = os.path.join(BASE_DIR, "data", "processed")
REPORTS_DIR = os.path.join(BASE_DIR, "data", "reports")

STAGED_COLS = ["id", "title", "company", "location", "employment_type",
               "posted_date", "job_category", "experience_text",
               "salary_raw", "description_raw"]


def ensure_db():
    """Apply schema if the jobs table does not exist."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='jobs'")
    if not cur.fetchone() and os.path.exists(SCHEMA_PATH):
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            cur.executescript(f.read())
        conn.commit()
    conn.close()


def _row_hash(r) -> str:
    key = "|".join(str(r.get(c) or "") for c in
                   ["title", "company", "location", "salary_raw", "description_raw"])
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def transform_row(r: dict) -> dict:
    """Pure transformation of one staged row -> cleaned job dict."""
    company, industry = parse_company_info(r.get("company"))
    location = normalize_location(r.get("location"))
    title = normalize_title(r.get("title"))
    emp_type = normalize_employment_type(r.get("employment_type"))

    sal = parse_salary(r.get("salary_raw"))
    exp = parse_experience(r.get("description_raw"), r.get("experience_text"),
                           r.get("title"))
    skills = extract_skills(r.get("description_raw"), r.get("experience_text"),
                            r.get("title"))

    # Posted date: prefer scraped value, else staging timestamp, else NULL
    posted = r.get("posted_date") or ""
    try:
        pd.Timestamp(posted)
    except Exception:
        posted = ""

    return {
        "company_raw": r.get("company"), "company": company, "industry": industry,
        "location": location, "title": title, "employment_type": emp_type,
        "job_category": (r.get("job_category") or "").strip() or None,
        "salary_min": sal["min"], "salary_max": sal["max"], "salary_avg": sal["avg"],
        "salary_is_hourly": sal["is_hourly"], "salary_status": sal["status"],
        "experience_min_years": exp["min_years"],
        "experience_max_years": exp["max_years"],
        "experience_years": exp["years"],
        "experience_level": exp["level"],
        "experience_status": exp["status"],
        "skills": skills,
        "description": r.get("description_raw"),
        "posted_date": posted or None,
        "staged_id": r.get("id"),
    }


def _get_or_create(cur, table: str, id_col: str, name_col: str, name: str):
    cur.execute(f"INSERT OR IGNORE INTO {table} ({name_col}) VALUES (?)", (name,))
    cur.execute(f"SELECT {id_col} FROM {table} WHERE {name_col} = ?", (name,))
    return cur.fetchone()[0]


def run_etl() -> dict:
    print("=" * 60)
    print("       ETL PIPELINE: staged_jobs -> normalized analytics DB")
    print("=" * 60)
    ensure_db()
    for d in (PROCESSED_DIR, REPORTS_DIR):
        os.makedirs(d, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()

    cur.execute(
        f"SELECT {', '.join(STAGED_COLS)} FROM staged_jobs WHERE is_processed = 0")
    cols = [d[0] for d in cur.description]
    raw_rows = [dict(zip(cols, row)) for row in cur.fetchall()]

    if not raw_rows:
        print("[ETL] No unprocessed staged rows. Nothing to do.")
        conn.close()
        return {"processed": 0}

    df_raw = pd.DataFrame(raw_rows)
    print(f"[ETL] Staged rows to process: {len(df_raw)}")

    # ---- 1. Quality assessment BEFORE cleaning -------------------------
    quality_before = assess_raw(df_raw)
    print(f"[Quality] BEFORE -> {json.dumps(quality_before, indent=2)}")

    # ---- 2. Deduplicate -------------------------------------------------
    df_raw["_hash"] = df_raw.apply(_row_hash, axis=1)
    before_dedupe = len(df_raw)
    df_raw = df_raw.drop_duplicates(subset=["_hash"], keep="first")
    dupes_removed = before_dedupe - len(df_raw)
    print(f"[ETL] Removed {dupes_removed} duplicate staged rows")

    # ---- 3. Transform ----------------------------------------------------
    cleaned, issues = [], []
    for _, r in df_raw.iterrows():
        row = r.to_dict()
        c = transform_row(row)

        # Validation flags (record kept, issue logged - never silently dropped)
        if c["salary_status"] in ("missing", "unparseable"):
            issues.append({"staged_id": c["staged_id"], "issue": "salary",
                           "detail": c["salary_status"],
                           "raw": row.get("salary_raw")})
        elif c["salary_status"] == "out_of_range":
            issues.append({"staged_id": c["staged_id"], "issue": "salary_out_of_range",
                           "detail": str(row.get("salary_raw")), "raw": row.get("salary_raw")})
            c["salary_min"] = c["salary_max"] = c["salary_avg"] = None
        if c["experience_status"] == "missing":
            issues.append({"staged_id": c["staged_id"], "issue": "experience",
                           "detail": "no experience info", "raw": ""})
        if not c["skills"]:
            issues.append({"staged_id": c["staged_id"], "issue": "no_skills",
                           "detail": "", "raw": ""})
        cleaned.append(c)

    # ---- 4. Load into normalized tables ----------------------------------
    inserted, failed = 0, 0
    for c in cleaned:
        try:
            cur.execute(
                "INSERT OR IGNORE INTO companies (name, industry) VALUES (?, ?)",
                (c["company"], c["industry"]))
            if c["industry"] != "Unspecified":
                cur.execute(
                    "UPDATE companies SET industry=? WHERE name=? AND industry='Unspecified'",
                    (c["industry"], c["company"]))
            company_id = _get_or_create(cur, "companies", "company_id", "name", c["company"])

            if c["location"] == "Unknown":
                location_id = None
            else:
                location_id = _get_or_create(cur, "locations", "location_id", "name", c["location"])

            cur.execute(
                """INSERT OR IGNORE INTO jobs
                   (company_id, location_id, title, job_category, employment_type,
                    salary_min, salary_max, salary_avg, salary_is_hourly,
                    experience_min_years, experience_max_years, experience_years,
                    experience_level, description, posted_date)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (company_id, location_id, c["title"], c["job_category"], c["employment_type"],
                 c["salary_min"], c["salary_max"], c["salary_avg"], c["salary_is_hourly"],
                 c["experience_min_years"], c["experience_max_years"], c["experience_years"],
                 c["experience_level"], c["description"], c["posted_date"]))
            cur.execute(
                "SELECT job_id FROM jobs WHERE company_id=? AND title=? AND "
                "COALESCE(location_id,-1)=COALESCE(?,-1) AND posted_date IS ? AND "
                "description IS ?",
                (company_id, c["title"], location_id, c["posted_date"], c["description"]))
            row = cur.fetchone()
            if not row:
                failed += 1
                continue
            job_id = row[0]

            for skill in c["skills"]:
                skill_id = _get_or_create(cur, "skills", "skill_id", "name", skill)
                cur.execute(
                    "INSERT OR IGNORE INTO job_skills (job_id, skill_id) VALUES (?, ?)",
                    (job_id, skill_id))

            cur.execute("UPDATE staged_jobs SET is_processed=1 WHERE id=?",
                        (c["staged_id"],))
            inserted += 1
        except sqlite3.Error as exc:
            failed += 1
            print(f"[DB Error] staged_id={c['staged_id']}: {exc}")

    conn.commit()

    # ---- 5. Exports -------------------------------------------------------
    export_cleaned_csv(cleaned)
    quality_after = assess_clean(pd.DataFrame(cleaned))

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "run_timestamp": ts,
        "staged_rows": len(raw_rows),
        "duplicates_removed": dupes_removed,
        "jobs_inserted": inserted,
        "jobs_failed": failed,
        "quality_before": quality_before,
        "quality_after": quality_after,
        "issues_count": len(issues),
        "issues_by_type": pd.Series([i["issue"] for i in issues]).value_counts().to_dict(),
    }
    report_path = os.path.join(REPORTS_DIR, f"data_quality_{ts}.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    if issues:
        issues_df = pd.DataFrame(issues)
        issues_df.to_csv(os.path.join(REPORTS_DIR, f"quality_issues_{ts}.csv"),
                         index=False)

    conn.close()
    print(f"[ETL] Inserted {inserted} jobs ({failed} failed). "
          f"Report: {report_path}")
    print("=" * 60)
    return report


def export_cleaned_csv(cleaned: list):
    """Write cleaned dataset (one row per job, skills pipe-joined) to CSV."""
    rows = []
    for c in cleaned:
        rows.append({
            "title": c["title"], "company": c["company"], "industry": c["industry"],
            "location": c["location"], "employment_type": c["employment_type"],
            "job_category": c["job_category"],
            "salary_min": c["salary_min"], "salary_max": c["salary_max"],
            "salary_avg": c["salary_avg"], "salary_is_hourly": c["salary_is_hourly"],
            "experience_min_years": c["experience_min_years"],
            "experience_max_years": c["experience_max_years"],
            "experience_years": c["experience_years"],
            "experience_level": c["experience_level"],
            "skills": "|".join(c["skills"]),
            "posted_date": c["posted_date"],
            "description": (c["description"] or "")[:500],
        })
    df = pd.DataFrame(rows)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    for name in (f"jobs_cleaned_{ts}.csv", "jobs_cleaned_latest.csv"):
        df.to_csv(os.path.join(PROCESSED_DIR, name), index=False)
    print(f"[ETL] Cleaned CSV -> {os.path.join(PROCESSED_DIR, 'jobs_cleaned_latest.csv')} "
          f"({len(df)} rows)")


if __name__ == "__main__":
    run_etl()
