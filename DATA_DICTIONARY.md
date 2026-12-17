# Data Dictionary

Two datasets are produced by the pipeline:

1. **Raw scrape** — `data/raw/jobs_raw_*.csv` (immutable snapshot of what the
   scraper saw, before any cleaning)
2. **Cleaned dataset** — `data/processed/jobs_cleaned_latest.csv` (one row per
   job after deduplication, parsing, normalization and validation)

The authoritative store is the normalized SQLite database
`database/job_market.db` (tables below). Column names match across CSV and DB.

---

## Raw staged record (`staged_jobs` / raw CSV)

| Column | Type | Description |
|---|---|---|
| `id` | int | Staging primary key (DB only) |
| `title` | text | Job title as scraped (may contain casing noise) |
| `company` | text | Company string, often `"Name (Industry: X)"` |
| `location` | text | Free-text location; may be empty |
| `employment_type` | text | e.g. Full-time, Part-time, Contract, Internship |
| `posted_date` | text | ISO date `YYYY-MM-DD` as advertised |
| `job_category` | text | Portal category label |
| `experience_text` | text | Raw experience sentence(s) |
| `salary_raw` | text | Original salary string (many formats) |
| `description_raw` | text | Full job description HTML→text |
| `scraped_at` | datetime | When the row was staged (DB only) |
| `is_processed` | int | ETL flag: 0 pending, 1 processed |

## Cleaned job (`jobs_cleaned_latest.csv` / `jobs` table)

| Column | Type | Cleaning rule |
|---|---|---|
| `title` | text | Case-normalized; `sr.`→Senior, `jr.`→Junior; tool names kept canonical (SQL, Excel, Tableau) |
| `company` | text | Industry suffix stripped |
| `industry` | text | Parsed from `(Industry: X)` suffix; `Unspecified` if absent |
| `location` | text | Canonicalized via alias table (e.g. "New York"→"New York, NY", "Remote - US"→"Remote"); `Unknown` if missing |
| `employment_type` | text | Normalized to Full-time / Part-time / Contract / Internship / Unknown |
| `job_category` | text | As scraped |
| `salary_min` / `salary_max` / `salary_avg` | real (USD/yr) | Parsed from free text; hourly rates annualized ×2080; `k` suffix→×1000; bare `90 - 120`→$k. NULL when missing/unparseable/out-of-range |
| `salary_is_hourly` | int | 1 if source was an hourly rate |
| `experience_min_years` / `experience_max_years` | int | Parsed `N-M`, `N+` (max=N+3), or `N` (max=N+2) years; NULL if unspecified |
| `experience_years` | int | Representative midpoint (avg of min/max, floored) |
| `experience_level` | text | Entry (≤2y), Mid (3–5y), Senior (≥6y), Unspecified — from parsed years, else seniority keywords |
| `skills` | text (CSV) / rows (DB) | Canonical skill names extracted via regex dictionary (~40 skills); CSV joins with `|` |
| `posted_date` | text | ISO date; NULL if invalid |
| `description` | text | Raw description (HTML tags stripped at scrape time) |

## Relational tables (`database/job_market.db`)

- **companies**(`company_id`, `name` UNIQUE, `industry`)
- **locations**(`location_id`, `name` UNIQUE)
- **jobs**(`job_id` PK, FKs → companies, locations; UNIQUE natural key
  `(company_id, title, location_id, posted_date, description)`)
- **skills**(`skill_id`, `name` UNIQUE)
- **job_skills**(`job_id`, `skill_id`, composite PK — many-to-many bridge)
- **staged_jobs** — raw landing zone (see above)

## Key assumptions & limitations

- Salaries are **annual USD**; hourly postings are annualized at 2,080 h/yr.
- "Up to $X" postings estimate `min = 0.75·X`, `avg = 0.875·X` (documented guess).
- Missing salaries/experience are kept as NULL and counted in the data-quality
  report (`data/reports/data_quality_*.json`) — never silently dropped.
- Skill extraction is keyword/regex based on the description; it detects
  *mentioned* skills, not verified competencies.
- `posted_date` drives monthly trend analysis; the mock portal generates
  dates over ~12 months, so forecasts are baseline estimates only.
- The dataset is **synthetic mock data** — patterns are realistic but not
  representative of any real labor market.
