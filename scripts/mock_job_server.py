"""
Mock Job Board Server
=====================
Serves paginated HTML job listings that simulate a real job portal.
The generated data intentionally contains real-world messiness:
  - Multiple salary formats (ranges, hourly, 'competitive', missing)
  - Inconsistent experience phrasing
  - Inconsistent skill naming (PostgreSQL vs Postgres, MS Excel vs Excel)
  - Missing values (salary, location)
  - Duplicate listings across pages
  - Varied posted dates spanning ~12 months (supports trend analysis)

Run:  python scripts/mock_job_server.py   ->  http://localhost:8080/jobs
"""

import http.server
import socketserver
import urllib.parse
import random
import datetime

PORT = 8765
random.seed(42)

# ---------------------------------------------------------------------------
# Reference data pools
# ---------------------------------------------------------------------------

COMPANIES = [
    {"name": "FinanceCorp", "industry": "Finance"},
    {"name": "WealthTree Advisors", "industry": "Finance"},
    {"name": "Apex Trading Group", "industry": "Finance"},
    {"name": "Meridian Bank", "industry": "Finance"},
    {"name": "HealthTech Solutions", "industry": "Healthcare"},
    {"name": "MedData Research", "industry": "Healthcare"},
    {"name": "BioCare Analytics", "industry": "Healthcare"},
    {"name": "Vitalis Health", "industry": "Healthcare"},
    {"name": "Logistics360", "industry": "Logistics"},
    {"name": "SupplyChain.AI", "industry": "Logistics"},
    {"name": "Global Cargo Systems", "industry": "Logistics"},
    {"name": "SwiftMove Freight", "industry": "Logistics"},
    {"name": "Quantum AI", "industry": "Tech"},
    {"name": "CloudSync Technologies", "industry": "Tech"},
    {"name": "SaaSify Inc.", "industry": "Tech"},
    {"name": "NexGen Softworks", "industry": "Tech"},
    {"name": "RetailMetrics Co.", "industry": "Retail"},
    {"name": "ShopSmart Analytics", "industry": "Retail"},
    {"name": "GreenEnergy Co.", "industry": "Energy"},
    {"name": "EcoPower Systems", "industry": "Energy"},
]

# Titles intentionally include casing/abbreviation inconsistencies.
# (title, weight) — weighted so mid-level roles dominate, like a real market.
TITLES = [
    ("Junior Data Analyst", 6),
    ("Data Analyst", 10),
    ("Data Analyst", 8),          # duplicate weight = more frequent
    ("Senior Data Analyst", 7),
    ("Data Scientist", 5),
    ("Lead Business Intelligence Engineer", 4),
    ("Analytics Specialist", 6),
    ("Machine Learning Analyst", 4),
    ("Operations Data Analyst", 5),
    ("Reporting Analyst (Excel & SQL)", 5),
    ("Data Visualization Analyst (Tableau)", 5),
    ("Business Intelligence Analyst", 6),
    ("Financial Data Analyst", 5),
    ("Marketing Analyst", 5),
    ("Data Engineer (Analytics)", 3),
    ("Associate Data Analyst", 4),
]

# (display location, canonical city) — used to inject location noise
LOCATIONS = [
    "New York, NY", "San Francisco, CA", "Chicago, IL", "Austin, TX",
    "London, UK", "Remote", "Boston, MA", "Seattle, WA",
    "New York", "san francisco, ca", "Chicago", "Remote - US",
    "Austin, Texas", "Bengaluru, India", "Toronto, Canada", "Berlin, Germany",
]

EMPLOYMENT_TYPES = ["Full-time", "Full Time", "Part-time", "Contract", "Contract-to-hire", "Internship"]

JOB_CATEGORIES = [
    "Data Analytics", "Business Intelligence", "Data Science",
    "Data Engineering", "Machine Learning", "Reporting",
]

# Salary text templates — deliberately messy.
SALARY_TEMPLATES = [
    "${min} - ${max} per year",
    "${mn}k - ${mx}k",
    "${min} - ${max} (negotiable)",
    "Up to ${max} annually",
    "${min} - ${max}",
    "Salary competitive",
    "Competitive package, around ${avg}k base",
    "${min} - ${max} USD per annum",
    "DOE",                               # Department of defense style noise
    "${hmin} - ${hmax} per hour",        # hourly noise
]

# Experience phrasing — deliberately varied.
EXP_TEMPLATES = [
    "{years} years of experience required.",
    "Requires {years}+ years of professional experience in analytics.",
    "Looking for {years} to {max_years} years of experience in a similar role.",
    "Ideal candidate has {years} years of working with SQL databases.",
    "Minimum {years} years experience preferred.",
    "This is an entry-level role, 0-2 years experience.",
    "Senior level role, requires {years} years of experience.",
    "Experience: {years} years (flexible for exceptional candidates).",
    "No experience necessary - training provided.",
]

# Skill pools with inconsistent naming.
SKILLS_POOL = [
    ["SQL", "Python", "Power BI"],
    ["SQL", "Tableau", "Excel"],
    ["SQL", "Python", "Tableau", "Machine Learning"],
    ["Excel", "Power BI"],
    ["SQL", "Python", "Machine Learning"],
    ["SQL", "Python", "Excel"],
    ["Python", "Tableau"],
    ["SQL", "Power BI", "Excel"],
    ["SQL", "Python", "Power BI", "Excel", "Machine Learning"],
    ["Excel", "Tableau"],
    ["SQL", "PostgreSQL", "Python", "dbt"],
    ["SQL", "Excel", "MS Excel", "VBA"],
    ["Python", "Pandas", "NumPy", "scikit-learn"],
    ["Tableau", "SQL", "Statistics"],
    ["Power BI", "DAX", "SQL", "Excel"],
]

DESCRIPTION_SNIPPETS = [
    "You will clean, transform, and analyze large datasets to drive business decisions.",
    "Strong communication skills are essential for presenting findings to stakeholders.",
    "You will partner with product and operations teams to define KPIs.",
    "Experience building dashboards and automated reporting is a plus.",
    "You should be comfortable writing clean, well-documented scripts.",
    "Familiarity with cloud data warehouses (Snowflake, BigQuery) is preferred.",
    "This role sits within the {dept} department and reports to the analytics lead.",
    "We offer mentorship, conference budgets, and a collaborative hybrid environment.",
]

DEPARTMENTS = ["Revenue", "Operations", "Product", "Marketing", "Finance", "Supply Chain"]

# ---------------------------------------------------------------------------
# Job pool generation
# ---------------------------------------------------------------------------

def _salary_text(title=""):
    """Salary scales with seniority so analytics show a real gradient."""
    t = title.lower()
    if "junior" in t or "intern" in t or "associate" in t:
        lo, hi = 45, 78
    elif "senior" in t or "lead" in t:
        lo, hi = 118, 185
    else:
        lo, hi = 68, 135
    template = random.choice(SALARY_TEMPLATES)
    if "${hmin}" in template:
        # Hourly rate scales loosely with seniority
        if "junior" in t or "intern" in t or "associate" in t:
            hlo, hhi = 22, 38
        elif "senior" in t or "lead" in t:
            hlo, hhi = 45, 70
        else:
            hlo, hhi = 32, 52
        hmin = random.randint(hlo, hhi)
        hmax = hmin + random.randint(5, 20)
        return (template
                .replace("${hmin}", f"${hmin}")
                .replace("${hmax}", f"${hmax}"))
    min_sal = random.randint(lo, hi)
    max_sal = min_sal + random.randint(15, 60)
    avg_sal = int((min_sal + max_sal) / 2)
    return (template
            .replace("${min}", f"${min_sal},000")
            .replace("${max}", f"${max_sal},000")
            .replace("${mn}", str(min_sal))
            .replace("${mx}", str(max_sal))
            .replace("${avg}", str(avg_sal)))


def _experience_text(title):
    title_l = title.lower()
    if "junior" in title_l or "intern" in title_l or "associate" in title_l:
        years = random.randint(0, 2)
        max_years = years + random.randint(1, 3)
    elif "senior" in title_l or "lead" in title_l:
        years = random.randint(6, 10)
        max_years = years + random.randint(2, 4)
    else:
        years = random.randint(2, 6)
        max_years = years + random.randint(1, 4)
    return random.choice(EXP_TEMPLATES).format(years=years, max_years=max_years)


def _posted_date():
    """Random date within the last ~12 months, ISO format."""
    days_ago = random.randint(0, 365)
    d = datetime.date.today() - datetime.timedelta(days=days_ago)
    return d.isoformat()


def _category_for(title):
    t = title.lower()
    if "engineer" in t:
        return "Data Engineering"
    if "machine learning" in t:
        return "Machine Learning"
    if "scientist" in t:
        return "Data Science"
    if "visualization" in t or "business intelligence" in t or "reporting" in t:
        return "Business Intelligence"
    if "reporting" in t:
        return "Reporting"
    return "Data Analytics"


def generate_job_pool(n=240):
    pool = []
    for i in range(n):
        company = random.choice(COMPANIES)
        title = random.choices([t for t, _ in TITLES],
                               weights=[w for _, w in TITLES], k=1)[0]
        location = random.choice(LOCATIONS)
        skills = random.choice(SKILLS_POOL)
        skills_str = ", ".join(skills)

        dept = random.choice(DEPARTMENTS)
        snippets = random.sample(DESCRIPTION_SNIPPETS, k=random.randint(2, 4))
        snippets = [s.format(dept=dept) for s in snippets]

        description = (
            f"<p>We are seeking a talented {title} to join our {company['industry']} "
            f"team at {company['name']}.</p>"
            f"<p>In this role you will analyze key business metrics, write analytical "
            f"reports, and deliver insights to stakeholders.</p>"
            f"<p>Technical environment: {skills_str}. Specifically, we expect you to "
            f"write clean scripts and query databases.</p>"
            + "".join(f"<p>{s}</p>" for s in snippets)
            + f"<p>{_experience_text(title)}</p>"
        )

        # Occasional noise rewrites
        if random.random() > 0.85:
            description = description.replace("Power BI", "PowerBI").replace(
                "Machine Learning", "ML").replace("PostgreSQL", "Postgres")

        # ~6% of listings intentionally omit salary entirely
        salary = "" if random.random() < 0.06 else _salary_text(title)
        # ~4% omit location
        loc_display = "" if random.random() < 0.04 else location

        pool.append({
            "id": i + 1,
            "title": title,
            "company": company["name"],
            "industry": company["industry"],
            "location": loc_display,
            "employment_type": random.choice(EMPLOYMENT_TYPES),
            "posted_date": _posted_date(),
            "category": _category_for(title),
            "experience_text": _experience_text(title),
            "salary": salary,
            "description": description,
        })

    # Inject deliberate duplicates (~4% of pool repeats an earlier listing)
    n_dupes = int(n * 0.04)
    for _ in range(n_dupes):
        src = random.choice(pool[: n - n_dupes])
        dupe = dict(src)
        dupe["id"] = len(pool) + 1
        pool.append(dupe)

    return pool


JOB_POOL = generate_job_pool()
PAGE_SIZE = 12


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class MockJobBoardHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # silence default request logs

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)

        if parsed.path in ("/", "/jobs"):
            self._serve_jobs(query)
        elif parsed.path == "/health":
            self._send_html(200, "<h1>OK</h1>")
        else:
            self._send_html(404, "<h1>404 Not Found</h1>")

    # -- helpers ---------------------------------------------------------

    def _send_html(self, status, body):
        self.send_response(status)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def _meta_span(self, label, cls, value):
        if not value:
            return ""
        return (f'<span class="{cls}">{label}: {value}</span>')

    def _serve_jobs(self, query):
        try:
            page = max(1, int(query.get("page", ["1"])[0]))
        except ValueError:
            page = 1

        start = (page - 1) * PAGE_SIZE
        jobs = JOB_POOL[start:start + PAGE_SIZE]
        total_pages = (len(JOB_POOL) + PAGE_SIZE - 1) // PAGE_SIZE

        if not jobs:
            self._send_html(404, "<h1>Error 404: No more jobs found</h1>")
            return

        parts = ["""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>Mock Job Board - Analytics Market</title>
<style>
 body{font-family:sans-serif;background:#f4f6f9;color:#333;margin:0;padding:20px}
 .header{background:#2c3e50;color:#fff;padding:20px;text-align:center;border-radius:8px;margin-bottom:20px}
 .job-card{background:#fff;border-radius:8px;padding:20px;margin-bottom:15px;box-shadow:0 2px 4px rgba(0,0,0,.05)}
 .job-title{font-size:1.4em;color:#2980b9;margin-top:0}
 .company-info{font-weight:bold;color:#555}
 .meta{color:#888;font-size:.9em;margin-bottom:8px}
 .meta span{margin-right:14px}
 .salary{color:#e74c3c;font-weight:bold}
 .experience{color:#6c5ce7;font-size:.9em;margin-bottom:8px}
 .description{line-height:1.5;color:#555}
 .pagination{text-align:center;margin-top:30px;font-size:1.1em}
 .pagination a{margin:0 10px;color:#2980b9;text-decoration:none;font-weight:bold}
</style></head><body>
<div class="header"><h1>Mock Job Board</h1>
<p>Simulating live job listings for analytics &amp; data roles</p></div>
"""]

        for job in jobs:
            meta_bits = [
                self._meta_span("Location", "location", job["location"]),
                f'<span class="employment-type">Type: {job["employment_type"]}</span>' if job["employment_type"] else "",
                f'<span class="posted-date">Posted: {job["posted_date"]}</span>',
                f'<span class="job-category">Category: {job["category"]}</span>',
            ]
            parts.append(f"""
<div class="job-card" id="job-{job['id']}">
  <h2 class="job-title">{job['title']}</h2>
  <p class="company-info">{job['company']} (Industry: {job['industry']})</p>
  <p class="meta">{' | '.join(b for b in meta_bits if b)}</p>
  <p class="salary">{('Salary: <span class="salary-text">' + job['salary'] + '</span>') if job['salary'] else ''}</p>
  <p class="experience">{job['experience_text']}</p>
  <div class="description">{job['description']}</div>
</div>""")

        parts.append('<div class="pagination">')
        if page > 1:
            parts.append(f'<a id="prev-page" href="/jobs?page={page-1}">&laquo; Previous</a>')
        parts.append(f"<span>Page {page} of {total_pages}</span>")
        if page < total_pages:
            parts.append(f'<a id="next-page" href="/jobs?page={page+1}">Next &raquo;</a>')
        parts.append("</div></body></html>")

        self._send_html(200, "\n".join(parts))


if __name__ == "__main__":
    class ReusableTCPServer(socketserver.TCPServer):
        allow_reuse_address = True

    with ReusableTCPServer(("", PORT), MockJobBoardHandler) as httpd:
        print(f"Mock Job Server running on http://localhost:{PORT}/jobs "
              f"({len(JOB_POOL)} listings, {PAGE_SIZE}/page). Ctrl+C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping mock server...")
            httpd.shutdown()
