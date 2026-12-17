# Market Intelligence: Job Market & Skill Demand Predictor

An end-to-end **data analytics portfolio project** that collects job listings
from a reproducible mock job portal, cleans unstructured text into a normalized
relational dataset, and answers real business questions about hiring demand,
salaries, locations and skills.

> **Analytical work is the product.** The scraper and dashboard exist to
> support a pipeline whose core is data quality, EDA, SQL analytics,
> statistical analysis and insight generation.

---

## 1. Business problem

Job seekers and analysts lack easy answers to questions like:

- Which technical skills do employers demand most?
- What does experience level pay?
- Which locations concentrate opportunity — especially for juniors?
- Which skills command a salary premium?
- Which skill combinations should be learned together?

This project answers those questions with a reproducible data pipeline and an
interactive BI dashboard — every number is computed from the dataset, nothing
is hardcoded.

## 2. Architecture

```
mock_job_server.py ──HTML──> scraper.py ──> staged_jobs (SQLite)
   (paginated portal)        (Requests+BS4)        │
                                                ▼
                              etl/pipeline.py  (dedupe → parse → validate → load)
                                                │
                        ┌───────────────────────┼────────────────────────┐
                        ▼                       ▼                        ▼
              normalized DB              cleaned CSV              quality reports
           (companies/locations/jobs/    data/processed/          data/reports/
            skills/job_skills)
                        │
        ┌───────────────┼──────────────────┬─────────────────┐
        ▼               ▼                  ▼                 ▼
  analytics.sql    analysis/*.py      api_server.py      EDA.ipynb
  (14 queries)     (EDA/insights/     (FastAPI REST)     (notebook)
                   forecasting)            │
                                     dashboard/ (Chart.js)
```

## 3. Technology stack

| Layer | Tools |
|---|---|
| Collection | Python, `requests`, `BeautifulSoup4`, stdlib `http.server` mock portal |
| Processing | `pandas`, `numpy`, `re`, custom ETL package (`etl/`) |
| Database | SQLite (normalized 3NF-style schema) + SQL analytics pack |
| Analysis | `analysis/` modules, `analysis/EDA.ipynb`, pure-Python OLS predictor |
| Backend | FastAPI + uvicorn (REST API, read-only SQL sandbox, report export) |
| Frontend | HTML/CSS/JS + Chart.js (dark-mode BI dashboard) |
| Testing | pytest (45 tests) |

## 4. Quick start

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the full pipeline (starts mock server, scrapes, cleans, analyzes)
python scripts/generate_demo.py

# 3. Start the dashboard API
python scripts/api_server.py
#    open http://localhost:8000
```

Or run stages individually:

```powershell
python scripts/mock_job_server.py      # terminal 1 — portal on :8765
python scripts/scraper.py              # terminal 2 — scrape → data/raw + staging
python -m etl.pipeline                 # clean → normalized DB + CSV + quality report
python scripts/run_analytics.py        # execute analytics.sql → data/reports/sql/*.csv
python scripts/salary_predictor.py     # train salary model → database/salary_model.json
python scripts/api_server.py           # dashboard backend on :8000
```

> Port note: the mock portal uses **8765** (8080 is commonly blocked on Windows).

## 5. What the pipeline does

### Scraping (`scripts/scraper.py`)
- Fetches paginated HTML with rotating User-Agents, polite random delays,
  timeout and HTTP-error handling.
- Parses each `.job-card` with BeautifulSoup; missing fields become `""`.
- Deduplicates listings via MD5 content hash; writes an immutable raw CSV to
  `data/raw/` and appends to `data/raw/scraper.log`.

### ETL (`etl/`)
- `parsers.py` — pure functions: company/industry split, location alias
  canonicalization, title case-normalization, employment-type mapping,
  **salary parsing** (ranges, `k` suffix, hourly→annual ×2080, "up to",
  point estimates, out-of-range flagging), **experience parsing**
  (`N-M`, `N+`, keyword fallback → Entry/Mid/Senior), and **skill extraction**
  (~40 canonical skills with alias handling: Postgres→PostgreSQL,
  MS Excel→Excel, PowerBI→Power BI, ML→Machine Learning).
- `quality.py` — before/after data-quality metrics (missingness, duplicates,
  salary parseability, date validity, description-length outliers).
- `pipeline.py` — dedupe → transform → validate → load into normalized tables
  → export cleaned CSV → write `data/reports/data_quality_*.json` +
  `quality_issues_*.csv`. **No record is silently deleted**: unparseable
  salaries/experience become NULL and are logged as issues.

### Database (`database/schema.sql`)
Normalized tables: `companies`, `locations`, `jobs`, `skills`, `job_skills`
(many-to-many), plus `staged_jobs` landing zone — with PKs, FKs, a natural-key
UNIQUE constraint and indexes.

### SQL analytics (`database/analytics.sql` + `scripts/run_analytics.py`)
14 documented queries covering: top skills, salary by title/experience,
top-paying locations, hiring companies, Python∧SQL jobs, Data-Analyst skill
demand, entry-level geography, Excel/Python/SQL pay comparison, company salary
premiums, skill co-occurrence, monthly posting trends, salary distribution and
per-skill salary premium. Each result exports to `data/reports/sql/*.csv`.

### EDA (`analysis/EDA.ipynb`)
A complete notebook: univariate distributions, bivariate salary/experience/
location/title/skill analyses, multivariate correlations & co-occurrence,
descriptive statistics with interpretation, IQR outlier inspection, and a
baseline skill-demand forecast. Supporting modules in `analysis/` are also
reused by the API (`salary_analysis`, `skill_analysis`, `location_analysis`,
`statistical helpers`, `forecasting`, `insights`).

### Forecasting (`analysis/forecasting.py`)
Per-skill monthly posting counts → ordinary least-squares trend → next-month
estimate with slope, R² and an explicit "estimate only" caveat.

### Dashboard (`dashboard/` + `scripts/api_server.py`)
- **6 KPI cards**: total listings, companies, avg & median salary, top skill,
  top location — all filter-aware.
- **12 charts**: top skills, salary histogram, jobs by location, salary by
  experience, jobs by company, skill comparison, salary-vs-experience scatter,
  monthly posting trend, employment-type doughnut, skill combinations,
  salary by title, skill salary premium.
- **9 filters**: title, location, company, industry, experience, employment
  type, category, skill, salary range, posted-date range — every chart and KPI
  recomputes server-side from SQLite.
- **Market Insights** — observations generated from live data (top skill,
  skill pairing, salary premium, experience gradient, location landscape,
  entry-level hotspots, Data-Analyst priorities, employment mix).
- **Forecast panel** — history vs next-month estimate with caveat + detail table.
- **Job Explorer** — searchable, paginated listing browser with detail panel.
- **SQL Playground** — read-only sandbox (SELECT/WITH only, keyword blocklist)
  with preset analyst queries and CSV export.
- **Resume Estimator** — skill extraction + OLS salary estimate from resume text.
- **Exports** — jobs/summary/insights CSV and a self-contained HTML analyst
  report (Print → Save as PDF).

## 6. Data quality & methodology notes

See `DATA_DICTIONARY.md` for every column and cleaning rule. Highlights:

- Missing salaries (~22% of listings, mostly "competitive"/"DOE" text) are
  preserved as NULL and counted in the quality report.
- Duplicate listings injected by the portal are removed by content hash.
- Hourly salaries are annualized (×2,080) and flagged `salary_is_hourly`.
- Skill demand measures *mentions in descriptions*, not verified proficiency.
- All data is **synthetic** — the mock portal generates realistic noise
  (inconsistent formats, missing fields, duplicates) but patterns are not a
  real labor-market sample.

## 7. Testing

```powershell
python -m pytest tests -q
```

45 tests cover: salary/experience/skill/location/title parsing, dedup
hashing, ETL transform, SQL-pack parsing & execution, schema integrity,
API endpoints (analytics, filters, insights, forecast, jobs, SQL sandbox
blocks, salary predictor, report exports).

## 8. Project structure

```
├── analysis/          # EDA.ipynb + reusable analysis modules
├── dashboard/         # index.html + app.js (Chart.js BI UI)
├── data/
│   ├── raw/           # immutable scrape CSVs + scraper.log
│   ├── processed/     # cleaned dataset CSVs
│   └── reports/       # quality reports + SQL result CSVs
├── database/
│   ├── schema.sql     # normalized schema (staging → marts)
│   ├── analytics.sql  # 14 documented analytical queries
│   └── job_market.db  # generated SQLite DB
├── etl/               # parsers.py, quality.py, pipeline.py
├── scripts/           # mock server, scraper, demo runner, API server,
│                      # analytics runner, notebook builder, predictor
├── tests/             # pytest suite
├── DATA_DICTIONARY.md # column-level documentation
└── README.md
```

## 9. Limitations & future work

- Synthetic data: patterns are illustrative, not market-real.
- Forecasts are univariate linear baselines — no seasonality or external
  features; R² values are reported honestly.
- Skill extraction is keyword-based (no NLP/embeddings).
- Salary parsing assumes USD and annualizes hourly at 2,080 h.
- Future: more portals/sources, skill-graph visualization, cohort analysis,
  PostgreSQL backend option, scheduled refreshes.
