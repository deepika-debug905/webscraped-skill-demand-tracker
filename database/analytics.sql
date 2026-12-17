-- ============================================================
-- SQL Analytics Pack — Market Intelligence: Job Market & Skill
-- Demand Predictor
--
-- Each query is preceded by a marker line:  -- @query_id | title
-- Run all queries + export CSVs:
--   python scripts/run_analytics.py
-- ============================================================

-- @q01_top_skills | Business Q: Which technical skills are most demanded by employers?
SELECT s.name AS skill,
       COUNT(*)  AS job_count,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM jobs), 1) AS pct_of_jobs
FROM job_skills js
JOIN skills s ON js.skill_id = s.skill_id
GROUP BY s.name
ORDER BY job_count DESC
LIMIT 10;

-- @q02_salary_by_title | Business Q: What is the average salary for each job title?
SELECT j.title,
       COUNT(*)                              AS openings,
       ROUND(AVG(j.salary_avg))              AS avg_salary,
       ROUND(AVG(j.salary_min))              AS avg_min,
       ROUND(AVG(j.salary_max))              AS avg_max
FROM jobs j
WHERE j.salary_avg IS NOT NULL
GROUP BY j.title
ORDER BY avg_salary DESC;

-- @q03_top_locations_salary | Business Q: Which locations offer the highest-paying jobs?
SELECT COALESCE(l.name, 'Unknown') AS location,
       COUNT(*)                     AS openings,
       ROUND(AVG(j.salary_avg))     AS avg_salary,
       ROUND(MIN(j.salary_avg))     AS lowest_avg_seen
FROM jobs j
LEFT JOIN locations l ON j.location_id = l.location_id
WHERE j.salary_avg IS NOT NULL
GROUP BY location
HAVING COUNT(*) >= 3
ORDER BY avg_salary DESC;

-- @q04_top_companies | Business Q: Which companies are hiring the most?
SELECT c.name        AS company,
       c.industry,
       COUNT(*)      AS openings,
       ROUND(AVG(j.salary_avg)) AS avg_salary
FROM jobs j
JOIN companies c ON j.company_id = c.company_id
GROUP BY c.name, c.industry
ORDER BY openings DESC
LIMIT 10;

-- @q05_python_and_sql | Business Q: How many jobs require Python AND SQL together?
SELECT j.title,
       COALESCE(l.name,'Unknown') AS location,
       ROUND(j.salary_avg)        AS salary_avg,
       j.experience_level
FROM jobs j
LEFT JOIN locations l ON j.location_id = l.location_id
WHERE j.job_id IN (
        SELECT js1.job_id FROM job_skills js1
        JOIN skills s1 ON js1.skill_id = s1.skill_id AND s1.name = 'Python'
        INTERSECT
        SELECT js2.job_id FROM job_skills js2
        JOIN skills s2 ON js2.skill_id = s2.skill_id AND s2.name = 'SQL'
      )
ORDER BY j.salary_avg DESC;

-- @q06_salary_by_experience | Business Q: How does experience level affect salary?
SELECT j.experience_level,
       COUNT(*)                AS openings,
       ROUND(AVG(j.salary_avg)) AS avg_salary,
       ROUND(AVG(j.experience_years),1) AS avg_years
FROM jobs j
WHERE j.salary_avg IS NOT NULL
GROUP BY j.experience_level
ORDER BY CASE j.experience_level
             WHEN 'Entry' THEN 1 WHEN 'Mid' THEN 2
             WHEN 'Senior' THEN 3 ELSE 4 END;

-- @q07_data_analyst_skills | Business Q: Which skills are most demanded for Data Analyst roles?
SELECT s.name AS skill, COUNT(*) AS job_count
FROM job_skills js
JOIN skills s  ON js.skill_id = s.skill_id
JOIN jobs j    ON js.job_id   = j.job_id
WHERE j.title LIKE '%Data Analyst%'
GROUP BY s.name
ORDER BY job_count DESC;

-- @q08_entry_jobs_by_location | Business Q: Where are entry-level opportunities concentrated?
SELECT COALESCE(l.name,'Unknown') AS location,
       COUNT(*) AS entry_openings,
       ROUND(AVG(j.salary_avg)) AS avg_salary
FROM jobs j
LEFT JOIN locations l ON j.location_id = l.location_id
WHERE j.experience_level = 'Entry'
GROUP BY location
ORDER BY entry_openings DESC;

-- @q09_skill_salary_compare | Business Q: Do Excel, Python, or SQL jobs pay more?
SELECT sk.name AS skill,
       COUNT(*) AS jobs_requiring,
       ROUND(AVG(j.salary_avg)) AS avg_salary,
       ROUND(AVG(j.experience_years),1) AS avg_years
FROM skills sk
JOIN job_skills js ON sk.skill_id = js.skill_id
JOIN jobs j        ON js.job_id   = j.job_id
WHERE sk.name IN ('Excel','Python','SQL')
  AND j.salary_avg IS NOT NULL
GROUP BY sk.name
ORDER BY avg_salary DESC;

-- @q10_company_avg_salary | Business Q: Which companies offer the highest average salary?
SELECT c.name AS company,
       COUNT(*) AS openings,
       ROUND(AVG(j.salary_avg)) AS avg_salary
FROM jobs j
JOIN companies c ON j.company_id = c.company_id
WHERE j.salary_avg IS NOT NULL
GROUP BY c.name
HAVING COUNT(*) >= 5
ORDER BY avg_salary DESC;

-- @q11_skill_combinations | Business Q: Which skill combinations appear most frequently?
SELECT s1.name AS skill_a, s2.name AS skill_b,
       COUNT(*) AS co_occurrences
FROM job_skills a
JOIN job_skills b ON a.job_id = b.job_id AND a.skill_id < b.skill_id
JOIN skills s1 ON a.skill_id = s1.skill_id
JOIN skills s2 ON b.skill_id = s2.skill_id
GROUP BY skill_a, skill_b
ORDER BY co_occurrences DESC
LIMIT 15;

-- @q12_postings_by_month | Business Q: How does job posting volume trend over time?
SELECT strftime('%Y-%m', j.posted_date) AS month,
       COUNT(*) AS postings,
       COUNT(DISTINCT j.company_id) AS active_companies
FROM jobs j
WHERE j.posted_date IS NOT NULL
GROUP BY month
ORDER BY month;

-- @q13_salary_stats | Business Q: What is the overall salary distribution?
WITH s AS (SELECT salary_avg FROM jobs WHERE salary_avg IS NOT NULL)
SELECT COUNT(*) AS n,
       ROUND(AVG(salary_avg))   AS mean,
       ROUND(MIN(salary_avg))   AS min,
       ROUND(MAX(salary_avg))   AS max
FROM s;

-- @q14_skills_with_salary_premium | Business Q: Which skills command a salary premium?
WITH skill_avg AS (
    SELECT s.name AS skill, AVG(j.salary_avg) AS avg_with
    FROM job_skills js
    JOIN skills s ON js.skill_id = s.skill_id
    JOIN jobs j   ON js.job_id   = j.job_id
    WHERE j.salary_avg IS NOT NULL
    GROUP BY s.name
),
overall AS (SELECT AVG(salary_avg) AS avg_all FROM jobs WHERE salary_avg IS NOT NULL)
SELECT sa.skill,
       ROUND(sa.avg_with) AS avg_salary_with_skill,
       ROUND(sa.avg_with - o.avg_all) AS premium_vs_overall
FROM skill_avg sa, overall o
ORDER BY premium_vs_overall DESC;
