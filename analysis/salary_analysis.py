"""Salary-focused analytical functions (used by EDA notebook + API)."""

import pandas as pd

from analysis.stats_utils import descriptive_stats, pearson_correlation


def salary_overview(jobs: pd.DataFrame) -> dict:
    s = jobs["salary_avg"].dropna()
    return {
        "overall": descriptive_stats(s),
        "coverage_pct": round(100 * len(s) / max(len(jobs), 1), 1),
    }


def salary_by_dimension(jobs: pd.DataFrame, col: str, min_count: int = 3) -> pd.DataFrame:
    """Avg/median salary + openings per value of `col`."""
    df = jobs[jobs["salary_avg"].notna()]
    g = df.groupby(col)["salary_avg"].agg(
        openings="count", avg_salary="mean", median_salary="median",
        min_salary="min", max_salary="max").reset_index()
    return g[g["openings"] >= min_count].sort_values("avg_salary", ascending=False)


def salary_by_experience(jobs: pd.DataFrame) -> pd.DataFrame:
    order = {"Entry": 0, "Mid": 1, "Senior": 2, "Unspecified": 3}
    df = salary_by_dimension(jobs, "experience_level", min_count=1)
    df["_o"] = df["experience_level"].map(order)
    return df.sort_values("_o").drop(columns="_o")


def salary_experience_correlation(jobs: pd.DataFrame) -> dict:
    return pearson_correlation(jobs, "experience_years", "salary_avg")


def salary_outliers(jobs: pd.DataFrame) -> pd.DataFrame:
    from analysis.stats_utils import iqr_outliers
    mask = iqr_outliers(jobs["salary_avg"])
    return jobs.loc[mask, ["title", "company", "location", "salary_avg",
                           "experience_level"]]


def salary_by_skill(jobs: pd.DataFrame, job_skills: pd.DataFrame) -> pd.DataFrame:
    """Average salary of jobs requiring each skill (with premium vs overall)."""
    merged = jobs[["job_id", "salary_avg"]].merge(job_skills, on="job_id")
    merged = merged[merged["salary_avg"].notna()]
    overall = merged["salary_avg"].mean()
    g = merged.groupby("skill")["salary_avg"].agg(
        jobs="count", avg_salary="mean", median_salary="median").reset_index()
    g["premium_vs_overall"] = g["avg_salary"] - overall
    return g.sort_values("avg_salary", ascending=False)
