"""Skill demand analytical functions."""

import pandas as pd


def skill_demand(jobs: pd.DataFrame, job_skills: pd.DataFrame) -> pd.DataFrame:
    """Count of jobs requiring each skill, with share of all jobs."""
    n_jobs = jobs["job_id"].nunique()
    g = job_skills.groupby("skill")["job_id"].nunique().reset_index(name="job_count")
    g["pct_of_jobs"] = (100 * g["job_count"] / max(n_jobs, 1)).round(1)
    return g.sort_values("job_count", ascending=False).reset_index(drop=True)


def skill_demand_by_title(jobs: pd.DataFrame, job_skills: pd.DataFrame,
                          title_pattern: str) -> pd.DataFrame:
    """Skill counts restricted to jobs whose title matches a LIKE pattern."""
    ids = jobs.loc[jobs["title"].str.contains(title_pattern, case=False, na=False),
                   "job_id"]
    sub = job_skills[job_skills["job_id"].isin(ids)]
    return (sub.groupby("skill")["job_id"].nunique().reset_index(name="job_count")
            .sort_values("job_count", ascending=False))


def skill_combinations(job_skills: pd.DataFrame, top_n: int = 15) -> pd.DataFrame:
    """Most frequent skill pairs co-occurring on the same job."""
    df = job_skills.sort_values(["job_id", "skill"])
    pairs = (df.merge(df, on="job_id")
               .query("skill_x < skill_y")
               .groupby(["skill_x", "skill_y"]).size().reset_index(name="count"))
    return pairs.sort_values("count", ascending=False).head(top_n)


def skill_demand_trend(db_path: str) -> pd.DataFrame:
    """Monthly postings per skill (for forecasting)."""
    conn = f"sqlite:///{db_path}"
    return pd.read_sql(
        """
        SELECT strftime('%Y-%m', j.posted_date) AS month,
               s.name AS skill, COUNT(*) AS postings
        FROM job_skills js
        JOIN skills s ON js.skill_id = s.skill_id
        JOIN jobs j   ON js.job_id   = j.job_id
        WHERE j.posted_date IS NOT NULL
        GROUP BY month, s.name
        ORDER BY month
        """,
        conn,
    )
