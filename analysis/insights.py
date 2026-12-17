"""
Market Insights generator.

Every observation is COMPUTED from the processed dataset at request time —
nothing is hardcoded. Each insight carries the numbers that produced it so the
dashboard can display evidence, not just claims.
"""

import pandas as pd


def generate_insights(jobs: pd.DataFrame, job_skills: pd.DataFrame) -> list:
    insights = []
    n = len(jobs)
    if n == 0:
        return [{"type": "warning", "text": "No processed job data available yet."}]

    has_sal = jobs["salary_avg"].notna()

    # 1. Most demanded skill overall
    if not job_skills.empty:
        top = (job_skills.groupby("skill")["job_id"].nunique()
               .sort_values(ascending=False))
        if len(top):
            s = top.index[0]
            insights.append({
                "type": "skill_demand",
                "title": "Top demanded skill",
                "text": (f"'{s}' appears in {int(top.iloc[0])} of {n} job "
                         f"postings ({top.iloc[0]/n*100:.0f}%)."),
            })

        # 2. Skill co-occurrence headline
        pairs = (job_skills.merge(job_skills, on="job_id")
                 .query("skill_x < skill_y")
                 .groupby(["skill_x", "skill_y"]).size().sort_values(ascending=False))
        if len(pairs):
            (a, b), cnt = pairs.index[0], int(pairs.iloc[0])
            insights.append({
                "type": "combination",
                "title": "Most common skill pairing",
                "text": (f"'{a}' + '{b}' co-occur in {cnt} postings — "
                         f"learn them together."),
            })

        # 3. Skill salary premium (top vs bottom, min 10 jobs each)
        merged = jobs[["job_id", "salary_avg"]].merge(job_skills, on="job_id")
        merged = merged[merged["salary_avg"].notna()]
        g = merged.groupby("skill")["salary_avg"].agg(["mean", "count"])
        g = g[g["count"] >= 10]
        if len(g) >= 2:
            hi, lo = g["mean"].idxmax(), g["mean"].idxmin()
            insights.append({
                "type": "salary_premium",
                "title": "Skill salary premium",
                "text": (f"Jobs requiring '{hi}' average "
                         f"${g.loc[hi,'mean']:,.0f} vs ${g.loc[lo,'mean']:,.0f} "
                         f"for '{lo}' — a ${g.loc[hi,'mean']-g.loc[lo,'mean']:,.0f} gap."),
            })

    # 4. Experience -> salary gradient
    if has_sal.any():
        lvl = (jobs[jobs["salary_avg"].notna()]
               .groupby("experience_level")["salary_avg"].mean())
        lvl = lvl[lvl.index != "Unspecified"]
        if len(lvl) >= 2:
            order = ["Entry", "Mid", "Senior"]
            lvl = lvl.reindex([x for x in order if x in lvl.index])
            if len(lvl) >= 2:
                first, last = lvl.index[0], lvl.index[-1]
                insights.append({
                    "type": "experience",
                    "title": "Experience premium",
                    "text": (f"Average salary rises from ${lvl.iloc[0]:,.0f} "
                             f"({first}) to ${lvl.iloc[-1]:,.0f} ({last}) — "
                             f"a {lvl.iloc[-1]/lvl.iloc[0]-1:+.0%} difference."),
                })

    # 5. Top location by openings & by pay
    loc = jobs.groupby("location").agg(
        openings=("job_id", "count"), avg_sal=("salary_avg", "mean"))
    loc = loc[loc["openings"] >= 3]
    if len(loc):
        top_open = loc["openings"].idxmax()
        paid = loc.dropna(subset=["avg_sal"])
        if len(paid):
            top_pay = paid["avg_sal"].idxmax()
            insights.append({
                "type": "location",
                "title": "Location landscape",
                "text": (f"'{top_open}' has the most openings ({int(loc.loc[top_open,'openings'])}); "
                         f"'{top_pay}' pays the highest average "
                         f"(${paid.loc[top_pay,'avg_sal']:,.0f})."),
            })

    # 6. Entry-level concentration
    entry = jobs[jobs["experience_level"] == "Entry"]
    if len(entry):
        el = entry.groupby("location").size().sort_values(ascending=False)
        share = el.iloc[0] / len(entry)
        insights.append({
            "type": "entry_level",
            "title": "Entry-level hotspots",
            "text": (f"{len(entry)} entry-level roles; '{el.index[0]}' holds "
                     f"{share:.0%} of them."),
        })

    # 7. Data Analyst specific demand
    da = jobs[jobs["title"].str.contains("Data Analyst", case=False, na=False)]
    if len(da) and not job_skills.empty:
        da_ids = set(da["job_id"])
        sub = job_skills[job_skills["job_id"].isin(da_ids)]
        if len(sub):
            t = sub.groupby("skill")["job_id"].nunique().sort_values(ascending=False)
            insights.append({
                "type": "data_analyst",
                "title": "For Data Analyst aspirants",
                "text": (f"Across {len(da)} Data Analyst postings, the most "
                         f"requested skills are: {', '.join(t.index[:3])}."),
            })

    # 8. Employment type mix
    et = jobs["employment_type"].value_counts(normalize=True)
    if len(et):
        top_et = et.index[0]
        insights.append({
            "type": "employment",
            "title": "Employment mix",
            "text": f"{top_et} roles make up {et.iloc[0]:.0%} of postings.",
        })

    return insights
