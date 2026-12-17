"""
Shared statistical helpers for the analysis layer.

Only numpy/pandas — no scipy dependency.
"""

import numpy as np
import pandas as pd


def descriptive_stats(series: pd.Series) -> dict:
    """Full descriptive statistics for a numeric series."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if s.empty:
        return {}
    q1, q2, q3 = s.quantile([0.25, 0.5, 0.75])
    iqr = q3 - q1
    return {
        "count": int(s.count()),
        "mean": float(s.mean()),
        "median": float(s.median()),
        "mode": float(s.mode().iloc[0]) if not s.mode().empty else None,
        "std": float(s.std()),
        "min": float(s.min()),
        "max": float(s.max()),
        "p25": float(q1), "p75": float(q3),
        "iqr": float(iqr),
        "skewness": float(s.skew()),
        "kurtosis": float(s.kurtosis()),
        # Tukey fences for outlier detection
        "lower_fence": float(q1 - 1.5 * iqr),
        "upper_fence": float(q3 + 1.5 * iqr),
    }


def iqr_outliers(series: pd.Series):
    """Return boolean mask of Tukey-fence outliers."""
    s = pd.to_numeric(series, errors="coerce")
    q1, q3 = s.quantile([0.25, 0.75])
    iqr = q3 - q1
    return (s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)


def pearson_correlation(df: pd.DataFrame, col_a: str, col_b: str):
    """Pearson r and coefficient of determination between two columns."""
    sub = df[[col_a, col_b]].apply(pd.to_numeric, errors="coerce").dropna()
    if len(sub) < 3:
        return {"r": None, "r_squared": None, "n": int(len(sub))}
    r = float(sub[col_a].corr(sub[col_b]))
    return {"r": r, "r_squared": float(r * r), "n": int(len(sub))}


def load_jobs(db_path: str) -> pd.DataFrame:
    """Load the cleaned jobs dataset joined with dimensions as a DataFrame."""
    conn = f"sqlite:///{db_path}"
    return pd.read_sql(
        """
        SELECT j.job_id, j.title, j.job_category, j.employment_type,
               j.salary_min, j.salary_max, j.salary_avg, j.salary_is_hourly,
               j.experience_min_years, j.experience_max_years, j.experience_years,
               j.experience_level, j.posted_date, j.description,
               c.name AS company, c.industry,
               COALESCE(l.name, 'Unknown') AS location
        FROM jobs j
        JOIN companies c ON j.company_id = c.company_id
        LEFT JOIN locations l ON j.location_id = l.location_id
        """,
        conn,
    )


def load_job_skills(db_path: str) -> pd.DataFrame:
    """Long-format job_id <-> skill table."""
    conn = f"sqlite:///{db_path}"
    return pd.read_sql(
        """
        SELECT js.job_id, s.name AS skill
        FROM job_skills js
        JOIN skills s ON js.skill_id = s.skill_id
        """,
        conn,
    )
