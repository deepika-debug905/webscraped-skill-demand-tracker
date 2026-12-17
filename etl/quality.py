"""
Data quality assessment.

Produces before/after cleaning quality metrics so every transformation
decision is measurable rather than silent.
"""

import pandas as pd


def assess_raw(df: pd.DataFrame) -> dict:
    """Quality metrics on the raw staged dataset."""
    n = len(df)
    report = {"row_count": n}
    if n == 0:
        return report

    for col in ["title", "company", "location", "employment_type",
                "posted_date", "job_category", "experience_text",
                "salary_raw", "description_raw"]:
        if col in df.columns:
            report[f"missing_{col}"] = int(df[col].isna().sum() + (df[col] == "").sum())

    # Duplicate detection on the natural key
    key_cols = [c for c in ["title", "company", "location", "salary_raw",
                            "description_raw"] if c in df.columns]
    dup_mask = df.duplicated(subset=key_cols, keep=False) if key_cols else pd.Series(False, index=df.index)
    report["duplicate_rows"] = int(dup_mask.sum())
    report["duplicate_pct"] = round(100 * report["duplicate_rows"] / n, 2)

    # Salary parseability
    from etl.parsers import parse_salary
    statuses = df["salary_raw"].fillna("").map(lambda s: parse_salary(s)["status"])
    report["salary_missing_or_unparseable"] = int((statuses != "ok").sum())
    report["salary_out_of_range"] = int((statuses == "out_of_range").sum())

    # Posted date validity
    if "posted_date" in df.columns:
        parsed = pd.to_datetime(df["posted_date"], errors="coerce")
        report["invalid_posted_date"] = int(parsed.isna().sum())

    # Description length outliers (extremely short/long)
    if "description_raw" in df.columns:
        lens = df["description_raw"].fillna("").str.len()
        report["description_under_50_chars"] = int((lens < 50).sum())
        report["description_over_5000_chars"] = int((lens > 5000).sum())

    return report


def assess_clean(df: pd.DataFrame) -> dict:
    """Quality metrics on the cleaned/validated dataset."""
    n = len(df)
    report = {"row_count": n}
    if n == 0:
        return report

    report["missing_salary_avg"] = int(df["salary_avg"].isna().sum()) if "salary_avg" in df else 0
    report["missing_experience_years"] = int(df["experience_years"].isna().sum()) if "experience_years" in df else 0
    report["missing_location"] = int((df.get("location", pd.Series(dtype=str)) == "Unknown").sum()) if "location" in df else 0
    report["missing_skills"] = int((df.get("skills", pd.Series(dtype=str)).fillna("") == "").sum()) if "skills" in df else 0

    if "salary_avg" in df:
        s = df["salary_avg"].dropna()
        report["salary_avg_median"] = float(s.median()) if len(s) else None
        report["salary_avg_mean"] = float(s.mean()) if len(s) else None

    return report
