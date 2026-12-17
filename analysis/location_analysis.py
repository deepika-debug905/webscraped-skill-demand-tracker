"""Location-focused analytical functions."""

import pandas as pd


def location_overview(jobs: pd.DataFrame, min_count: int = 3) -> pd.DataFrame:
    """Openings + salary stats per location."""
    g = jobs.groupby("location").agg(
        openings=("job_id", "count"),
        avg_salary=("salary_avg", "mean"),
        median_salary=("salary_avg", "median"),
        entry_openings=("experience_level", lambda s: (s == "Entry").sum()),
        senior_openings=("experience_level", lambda s: (s == "Senior").sum()),
    ).reset_index()
    g = g[g["openings"] >= min_count]
    g["entry_pct"] = (100 * g["entry_openings"] / g["openings"]).round(1)
    return g.sort_values("openings", ascending=False)


def top_hiring_locations(jobs: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    return (jobs.groupby("location").size().reset_index(name="openings")
            .sort_values("openings", ascending=False).head(n))


def entry_level_by_location(jobs: pd.DataFrame) -> pd.DataFrame:
    entry = jobs[jobs["experience_level"] == "Entry"]
    g = entry.groupby("location").agg(
        entry_openings=("job_id", "count"),
        avg_salary=("salary_avg", "mean")).reset_index()
    return g.sort_values("entry_openings", ascending=False)
