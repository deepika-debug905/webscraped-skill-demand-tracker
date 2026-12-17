-- ==========================================
-- Market Intelligence: Job Market & Skill Demand Predictor
-- Database Schema v2 (normalized, SQLite-compatible)
-- ==========================================

DROP TABLE IF EXISTS job_skills;
DROP TABLE IF EXISTS skills;
DROP TABLE IF EXISTS jobs;
DROP TABLE IF EXISTS locations;
DROP TABLE IF EXISTS companies;
DROP TABLE IF EXISTS staged_jobs;

-- 1. Staging: raw scraped listings (immutable-ish landing zone)
CREATE TABLE staged_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    employment_type TEXT,
    posted_date TEXT,
    job_category TEXT,
    experience_text TEXT,
    salary_raw TEXT,
    description_raw TEXT NOT NULL,
    scraped_at TEXT DEFAULT CURRENT_TIMESTAMP,
    is_processed INTEGER DEFAULT 0
);

-- 2. Dimension: Companies
CREATE TABLE companies (
    company_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    industry TEXT NOT NULL DEFAULT 'Unspecified'
);

-- 3. Dimension: Locations (canonical names)
CREATE TABLE locations (
    location_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

-- 4. Fact: Jobs (cleaned, validated)
CREATE TABLE jobs (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    location_id INTEGER,
    title TEXT NOT NULL,
    job_category TEXT,
    employment_type TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_avg REAL,
    salary_is_hourly INTEGER DEFAULT 0,
    experience_min_years INTEGER,
    experience_max_years INTEGER,
    experience_years INTEGER,          -- representative midpoint
    experience_level TEXT NOT NULL DEFAULT 'Unspecified'
        CHECK(experience_level IN ('Entry','Mid','Senior','Unspecified')),
    description TEXT,
    posted_date TEXT,
    FOREIGN KEY (company_id) REFERENCES companies(company_id) ON DELETE RESTRICT,
    FOREIGN KEY (location_id) REFERENCES locations(location_id) ON DELETE SET NULL
);

-- 5. Dimension: Skills (canonical names)
CREATE TABLE skills (
    skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

-- 6. Bridge: Job <-> Skills (many-to-many)
CREATE TABLE job_skills (
    job_id INTEGER NOT NULL,
    skill_id INTEGER NOT NULL,
    PRIMARY KEY (job_id, skill_id),
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE,
    FOREIGN KEY (skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE
);

-- Natural-key uniqueness. COALESCE is required because SQLite treats NULLs
-- as distinct inside UNIQUE constraints (location_id/posted_date/description
-- are nullable).
CREATE UNIQUE INDEX idx_jobs_natural_key ON jobs(
    company_id, title, COALESCE(location_id, -1),
    COALESCE(posted_date, ''), COALESCE(description, ''));

-- Indexes
CREATE INDEX idx_jobs_company ON jobs(company_id);
CREATE INDEX idx_jobs_location ON jobs(location_id);
CREATE INDEX idx_jobs_salary ON jobs(salary_avg);
CREATE INDEX idx_jobs_posted ON jobs(posted_date);
CREATE INDEX idx_jobs_level ON jobs(experience_level);
CREATE INDEX idx_job_skills_skill ON job_skills(skill_id);
CREATE INDEX idx_staged_processed ON staged_jobs(is_processed);
