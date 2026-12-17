"""
Builds analysis/EDA.ipynb programmatically so the notebook is valid JSON
and reproducible. Run:  python scripts/build_eda_notebook.py
"""

import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTEBOOK_PATH = os.path.join(BASE, "analysis", "EDA.ipynb")


def md(text):
    return {"cell_type": "markdown", "metadata": {},
            "source": text.strip().splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "metadata": {},
            "execution_count": None, "outputs": [],
            "source": text.strip().splitlines(keepends=True)}


cells = [
    md("""
# Market Intelligence — Exploratory Data Analysis (EDA)

**Job Market & Skill Demand Predictor**

This notebook explores the cleaned job-postings dataset produced by the ETL
pipeline (`etl/pipeline.py`). It covers:

- **Univariate analysis** — distributions of titles, salaries, experience,
  skills, locations, employment types
- **Bivariate analysis** — salary vs experience/location/title/skills/company
- **Multivariate analysis** — correlations, skill combinations, location × level
- **Statistical analysis** — descriptive statistics, IQR outlier detection,
  correlation coefficients, and interpretation
- **Skill-demand trend & baseline forecast**

> All numbers below are computed from `database/job_market.db`, which is
> populated by `python scripts/scraper.py` + `python -m etl.pipeline`.
"""),

    code("""
import sys, os
sys.path.insert(0, os.path.abspath('..'))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

from analysis.stats_utils import (load_jobs, load_job_skills,
                                  descriptive_stats, iqr_outliers,
                                  pearson_correlation)
from analysis.salary_analysis import (salary_overview, salary_by_dimension,
                                      salary_by_experience,
                                      salary_experience_correlation,
                                      salary_outliers, salary_by_skill)
from analysis.skill_analysis import (skill_demand, skill_demand_by_title,
                                     skill_combinations, skill_demand_trend)
from analysis.location_analysis import (location_overview,
                                        top_hiring_locations,
                                        entry_level_by_location)
from analysis.forecasting import forecast_skill_demand

sns.set_theme(style='darkgrid', palette='muted')
plt.rcParams['figure.figsize'] = (10, 5)

DB = os.path.abspath('../database/job_market.db')
jobs = load_jobs(DB)
job_skills = load_job_skills(DB)
print(f'Jobs loaded: {len(jobs)} | Job-skill links: {len(job_skills)}')
jobs.head()
"""),

    md("""
## 1. Dataset Overview

Check shape, missingness and basic structure before analysing.
"""),

    code("""
jobs.info()
print('\\nMissing values:')
jobs.isna().sum()
"""),

    md("""
## 2. Univariate Analysis

### 2.1 Job title distribution
Which roles dominate the market?
"""),

    code("""
title_counts = jobs['title'].value_counts()
plt.figure(figsize=(10, 6))
sns.barplot(x=title_counts.values, y=title_counts.index, color='#3b82f6')
plt.title('Job Openings by Title')
plt.xlabel('Number of Postings')
plt.tight_layout(); plt.show()
title_counts
"""),

    md("""
### 2.2 Salary distribution
Distribution of `salary_avg` (annualized USD). Note the right tail —
we quantify outliers statistically in §5.
"""),

    code("""
sal = jobs['salary_avg'].dropna()
plt.figure(figsize=(10, 5))
sns.histplot(sal, bins=25, kde=True, color='#10b981')
plt.title('Distribution of Average Advertised Salary')
plt.xlabel('Salary (USD)'); plt.ylabel('Frequency')
plt.tight_layout(); plt.show()
print(f'Jobs with salary data: {len(sal)} of {len(jobs)} ({len(sal)/len(jobs):.0%})')
"""),

    code("""
# Employment type & experience level distributions
fig, axes = plt.subplots(1, 2, figsize=(12, 4))
jobs['employment_type'].value_counts().plot.bar(ax=axes[0], color='#8b5cf6')
axes[0].set_title('Employment Type'); axes[0].tick_params(axis='x', rotation=30)
order = ['Entry', 'Mid', 'Senior', 'Unspecified']
jobs['experience_level'].value_counts().reindex(order).plot.bar(ax=axes[1], color='#f59e0b')
axes[1].set_title('Experience Level'); axes[1].tick_params(axis='x', rotation=0)
plt.tight_layout(); plt.show()
"""),

    md("""
### 2.3 Skill demand (univariate)
How often is each canonical skill requested?
"""),

    code("""
demand = skill_demand(jobs, job_skills)
plt.figure(figsize=(10, 6))
sns.barplot(data=demand.head(15), x='job_count', y='skill', color='#ec4899')
plt.title('Top 15 Most Demanded Skills')
plt.xlabel('Jobs Requiring Skill'); plt.tight_layout(); plt.show()
demand.head(15)
"""),

    md("""
### 2.4 Location demand
Where are the openings?
"""),

    code("""
locs = top_hiring_locations(jobs, 12)
plt.figure(figsize=(10, 5))
sns.barplot(data=locs, x='openings', y='location', color='#06b6d4')
plt.title('Job Openings by Location'); plt.xlabel('Postings')
plt.tight_layout(); plt.show()
"""),

    md("""
## 3. Bivariate Analysis

### 3.1 Salary vs experience level
Does seniority pay more?
"""),

    code("""
exp_sal = salary_by_experience(jobs)
print(exp_sal[['experience_level','openings','avg_salary','median_salary']])

fig, axes = plt.subplots(1, 2, figsize=(13, 4))
sns.boxplot(data=jobs, x='experience_level', y='salary_avg',
            order=['Entry','Mid','Senior'], ax=axes[0], color='#3b82f6')
axes[0].set_title('Salary by Experience Level')
jobs.plot.scatter(x='experience_years', y='salary_avg', alpha=0.5, ax=axes[1], color='#10b981')
axes[1].set_title('Salary vs Years of Experience')
axes[1].set_xlabel('Experience (years)'); axes[1].set_ylabel('Avg Salary')
plt.tight_layout(); plt.show()

print('\\nCorrelation (experience_years vs salary_avg):',
      pearson_correlation(jobs, 'experience_years', 'salary_avg'))
"""),

    md("""
### 3.2 Salary vs location
Which markets pay a premium?
"""),

    code("""
loc_sal = salary_by_dimension(jobs, 'location')
plt.figure(figsize=(11, 5))
sns.barplot(data=loc_sal.head(12), x='avg_salary', y='location', color='#f97316')
plt.title('Average Salary by Location (top markets)')
plt.xlabel('Average Salary (USD)'); plt.tight_layout(); plt.show()
loc_sal.head(12)
"""),

    md("""
### 3.3 Salary vs job title
Role-level compensation comparison.
"""),

    code("""
title_sal = salary_by_dimension(jobs, 'title')
plt.figure(figsize=(11, 6))
sns.barplot(data=title_sal, x='avg_salary', y='title', color='#a855f7')
plt.title('Average Salary by Job Title'); plt.xlabel('Avg Salary (USD)')
plt.tight_layout(); plt.show()
"""),

    md("""
### 3.4 Skill demand vs salary premium
Do certain skills correlate with higher pay?
"""),

    code("""
sk_sal = salary_by_skill(jobs, job_skills)
sk_sal = sk_sal[sk_sal['jobs'] >= 10].sort_values('avg_salary')
plt.figure(figsize=(10, 5))
sns.barplot(data=sk_sal, x='avg_salary', y='skill', color='#14b8a6')
plt.title('Average Salary of Jobs Requiring Each Skill (n>=10)')
plt.xlabel('Avg Salary (USD)'); plt.tight_layout(); plt.show()
sk_sal[['skill','jobs','avg_salary','premium_vs_overall']]
"""),

    md("""
### 3.5 Company hiring intensity
Who is hiring most, and what do they pay?
"""),

    code("""
comp = jobs.groupby('company').agg(openings=('job_id','count'),
                                   avg_salary=('salary_avg','mean')).reset_index()
plt.figure(figsize=(11, 5))
sns.barplot(data=comp.sort_values('openings', ascending=False).head(12),
            x='openings', y='company', color='#6366f1')
plt.title('Job Openings by Company'); plt.xlabel('Postings')
plt.tight_layout(); plt.show()
"""),

    md("""
## 4. Multivariate Analysis

### 4.1 Correlation structure
Numeric relationships across the dataset.
"""),

    code("""
num_cols = ['salary_avg','salary_min','salary_max','experience_years',
            'experience_min_years','experience_max_years']
corr = jobs[num_cols].corr()
plt.figure(figsize=(7, 5))
sns.heatmap(corr, annot=True, fmt='.2f', cmap='coolwarm', center=0)
plt.title('Correlation Matrix — Numeric Job Fields')
plt.tight_layout(); plt.show()
print('salary_avg ~ experience_years:', pearson_correlation(jobs,'experience_years','salary_avg'))
"""),

    md("""
### 4.2 Skill combinations
Which skills travel together? (co-occurrence counts)
"""),

    code("""
combos = skill_combinations(job_skills, top_n=12)
print(combos.to_string(index=False))

# Co-occurrence heatmap for top skills
top_skills = skill_demand(jobs, job_skills).head(8)['skill'].tolist()
sub = job_skills[job_skills['skill'].isin(top_skills)]
pivot = (sub.merge(sub, on='job_id')
         .query('skill_x < skill_y')
         .groupby(['skill_x','skill_y']).size().unstack(fill_value=0))
plt.figure(figsize=(8, 6))
sns.heatmap(pivot, annot=True, fmt='d', cmap='YlGnBu')
plt.title('Skill Pair Co-occurrence (top 8 skills)')
plt.tight_layout(); plt.show()
"""),

    md("""
### 4.3 Salary by location × experience level
Do some markets reward seniority more than others?
"""),

    code("""
piv = (jobs[jobs['salary_avg'].notna()]
       .groupby(['location','experience_level'])['salary_avg'].mean()
       .unstack())
piv = piv.reindex(columns=['Entry','Mid','Senior'])
piv = piv.loc[piv.notna().sum(axis=1).idxmax():]  # keep informative rows
plt.figure(figsize=(11, 5))
sns.heatmap(piv, annot=True, fmt='.0f', cmap='viridis')
plt.title('Average Salary — Location × Experience Level (USD)')
plt.tight_layout(); plt.show()
"""),

    md("""
## 5. Statistical Analysis

### 5.1 Descriptive statistics — salary
Why each measure matters is noted inline.
"""),

    code("""
stats = descriptive_stats(jobs['salary_avg'])
interpret = {
 'count':'sample size — how many postings disclose pay',
 'mean':'average — sensitive to high earners/outliers',
 'median':'middle value — robust central tendency for skewed pay data',
 'mode':'most frequent value — less meaningful for continuous salary',
 'std':'spread around the mean — how diverse salaries are',
 'min/max':'range bounds',
 'p25/p75':'quartiles — where the middle 50% of jobs sit',
 'iqr':'interquartile range — robust spread measure',
 'skewness':'asymmetry; >0 means a right tail of high salaries',
 'kurtosis':'tail heaviness; >0 means more extreme values than normal',
 'lower_fence/upper_fence':'Tukey fences — values beyond are outliers'}
for k, v in stats.items():
    print(f'{k:16s} = {v:>12,.2f}   # {interpret.get(k,"")}')
"""),

    code("""
# Outlier inspection: which jobs sit beyond the Tukey fences?
out = salary_outliers(jobs)
print(f'{len(out)} salary outliers (beyond 1.5×IQR fences):')
out.sort_values('salary_avg').head(10)
"""),

    md("""
### 5.2 Skill demand statistics
Demand share and salary premium per skill.
"""),

    code("""
demand_stats = skill_demand(jobs, job_skills).head(10).copy()
demand_stats['cum_pct'] = demand_stats['pct_of_jobs'].cumsum()
print(demand_stats.to_string(index=False))
print('\\nInterpretation: SQL/Excel/Python dominate; the top-3 skills cover '
      'a large share of all postings — they are the baseline toolkit.')
"""),

    md("""
## 6. Skill-Demand Trend & Baseline Forecast

Monthly posting counts per skill, with a least-squares trend line.
**These are estimates from ~12 months of data — treat as directional only.**
"""),

    code("""
trend = skill_demand_trend(os.path.abspath('../database/job_market.db'))
forecast = forecast_skill_demand(trend, horizon_months=3)
print(forecast[['skill','months_observed','slope_per_month','r_squared',
                'last_value','forecast_next_month','trend']].to_string(index=False))

# Visual: top-6 skills by volume, history + next-month forecast
import calendar
top6 = forecast.head(6)['skill'].tolist()
fig, axes = plt.subplots(2, 3, figsize=(15, 8), sharex=False)
for ax, skill in zip(axes.flat, top6):
    hist = trend[trend['skill']==skill].sort_values('month')
    ax.plot(hist['month'], hist['postings'], 'o-', label='actual')
    row = forecast[forecast['skill']==skill].iloc[0]
    if pd.notna(row['forecast_next_month']):
        nxt = pd.Period(row['last_month'], freq='M') + 1
        ax.plot([row['last_month'], str(nxt)], [row['last_value'], row['forecast_next_month']],
                's--', color='red', label='forecast')
    ax.set_title(skill, fontsize=10)
    ax.tick_params(axis='x', rotation=45, labelsize=8)
    ax.legend(fontsize=7)
plt.suptitle('Skill Demand — History vs Next-Month Baseline Forecast', fontsize=13)
plt.tight_layout(); plt.show()
"""),

    md("""
## 7. Conclusions & Recommendations

**What was analysed:** 240 scraped job postings cleaned through the ETL
pipeline — salary ranges, experience requirements, ~40 canonical skills,
locations, companies and posting dates.

**Key patterns identified:**
1. *Compensation gradient* — senior roles average materially more than
   entry-level; the IQR fences flag a small number of genuine outliers.
2. *Skill concentration* — a small set of foundational skills (SQL, Excel,
   Python) appears in the majority of postings.
3. *Skill premium* — some skills command above-average salaries; the premium
   table quantifies the gap.
4. *Location effects* — both volume and pay vary by market; entry-level
   supply is unevenly distributed.
5. *Combinations matter* — certain skill pairs co-occur far more often,
   suggesting curriculum/learning-path priorities.

**Decisions this supports:** which skills to learn first, which locations to
target at each career stage, and which role families offer the best
compensation trajectory. Forecasts are baseline linear estimates and should
be re-validated as more posting history accumulates.
"""),
]

notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.14"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

with open(NOTEBOOK_PATH, "w", encoding="utf-8") as f:
    json.dump(notebook, f, indent=1)
print(f"Notebook written to {NOTEBOOK_PATH} ({len(cells)} cells)")
