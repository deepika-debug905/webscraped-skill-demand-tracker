"""
ETL parsing & normalization functions.

Pure functions that transform raw scraped strings into structured values.
Each function documents the cleaning decision it makes so the methodology
is explicit and testable.
"""

import re

# ---------------------------------------------------------------------------
# Company
# ---------------------------------------------------------------------------

def parse_company_info(company_raw: str):
    """
    'FinanceCorp (Industry: Finance)' -> ('FinanceCorp', 'Finance')
    Missing suffix -> (name, 'Unspecified').
    """
    if not company_raw:
        return "Unknown", "Unspecified"
    m = re.match(r"^(.+?)\s*\(Industry:\s*(.+?)\)\s*$", company_raw.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return company_raw.strip(), "Unspecified"


# ---------------------------------------------------------------------------
# Location normalization
# ---------------------------------------------------------------------------

LOCATION_ALIASES = {
    "new york": "New York, NY",
    "new york, ny": "New York, NY",
    "new york city": "New York, NY",
    "nyc": "New York, NY",
    "san francisco": "San Francisco, CA",
    "san francisco, ca": "San Francisco, CA",
    "sf": "San Francisco, CA",
    "sf bay area": "San Francisco, CA",
    "chicago": "Chicago, IL",
    "chicago, il": "Chicago, IL",
    "austin": "Austin, TX",
    "austin, tx": "Austin, TX",
    "austin, texas": "Austin, TX",
    "remote": "Remote",
    "remote - us": "Remote",
    "remote (us)": "Remote",
    "remote - usa": "Remote",
    "work from home": "Remote",
    "boston": "Boston, MA",
    "boston, ma": "Boston, MA",
    "seattle": "Seattle, WA",
    "seattle, wa": "Seattle, WA",
    "london": "London, UK",
    "london, uk": "London, UK",
    "bengaluru": "Bengaluru, India",
    "bengaluru, india": "Bengaluru, India",
    "bangalore": "Bengaluru, India",
    "bangalore, india": "Bengaluru, India",
    "toronto": "Toronto, Canada",
    "toronto, canada": "Toronto, Canada",
    "berlin": "Berlin, Germany",
    "berlin, germany": "Berlin, Germany",
}


def normalize_location(raw: str):
    """
    Canonicalize location strings. Unknown/empty -> 'Unknown'.
    Documented decision: coarse-grained city-level normalization; state/country
    suffixes are preserved where present in the alias table.
    """
    if not raw or not raw.strip():
        return "Unknown"
    key = re.sub(r"\s+", " ", raw.strip().lower())
    key = re.sub(r"[,\-–]\s*(usa|us|united states)\s*$", "", key).strip()
    if key in LOCATION_ALIASES:
        return LOCATION_ALIASES[key]
    # Fallback: light title-casing of each comma-separated part
    parts = [p.strip().title() for p in raw.split(",") if p.strip()]
    return ", ".join(parts) if parts else "Unknown"


# ---------------------------------------------------------------------------
# Job title normalization
# ---------------------------------------------------------------------------

TITLE_ACRONYMS = {"sql", "bi", "ai", "ml", "it", "hr", "us", "uk", "api",
                  "etl", "kpi", "kpis", "dax", "vba", "r", "go", "c"}

_TITLE_FIXES = [
    (r"\bsr\.(?=\s|$|,)", "Senior"), (r"\bjr\.(?=\s|$|,)", "Junior"),
    (r"\bsr\s+(?=data|business|analytics|analyst)", "Senior ", ),
    (r"\bjr\s+(?=data|business|analytics|analyst)", "Junior ", ),
    (r"\bdata\s+analy(?:st|sts)\b", "Data Analyst"),
    (r"\bdata\s+sci(?:entist|entists)\b", "Data Scientist"),
]


_TITLE_WORD_FIXES = {
    "excel": "Excel", "tableau": "Tableau", "python": "Python",
    "power": "Power", "sql": "SQL", "bi": "BI", "ai": "AI", "ml": "ML",
}


def normalize_title(raw: str) -> str:
    """
    Normalize casing and common abbreviations.
    'sr. data analyst' -> 'Senior Data Analyst'; 'DATA ANALYST' -> 'Data Analyst'.
    """
    if not raw:
        return "Unknown"
    t = re.sub(r"\s+", " ", raw.strip())
    for pat, rep in _TITLE_FIXES:
        t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    words = []
    for w in t.split(" "):
        # Separate leading/trailing punctuation from the word core
        pre = ""
        while w and not w[0].isalnum():
            pre += w[0]
            w = w[1:]
        post = ""
        while w and not w[-1].isalnum():
            post = w[-1] + post
            w = w[:-1]
        wl = w.lower()
        if wl in TITLE_ACRONYMS:
            core = w.upper()
        elif wl in _TITLE_WORD_FIXES:
            core = _TITLE_WORD_FIXES[wl]
        elif w.isupper() and len(w) > 1:
            core = w.capitalize()
        else:
            core = w[:1].upper() + w[1:].lower() if w else w
        words.append(pre + core + post)
    result = " ".join(words)
    result = re.sub(r"\bpower\s+bi\b", "Power BI", result, flags=re.IGNORECASE)
    return result


# ---------------------------------------------------------------------------
# Employment type
# ---------------------------------------------------------------------------

def normalize_employment_type(raw: str) -> str:
    if not raw:
        return "Unknown"
    t = raw.lower()
    if "intern" in t:
        return "Internship"
    if "part" in t:
        return "Part-time"
    if "contract" in t:
        return "Contract"
    if "full" in t or "permanent" in t:
        return "Full-time"
    return raw.strip().title()


# ---------------------------------------------------------------------------
# Salary parsing
# ---------------------------------------------------------------------------

_HOURLY_RE = re.compile(r"\b(hour|hr|/hr|per hour|an hour|hourly)\b", re.I)
_ANNUAL_MIN, _ANNUAL_MAX = 20_000, 500_000
_HOURS_PER_YEAR = 2080  # 40h/week * 52 weeks


def _extract_numbers(text: str):
    """Return list of (value, is_k_suffix) ints found in text."""
    out = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?", text):
        num = float(m.group(1).replace(",", ""))
        if m.group(2):
            num *= 1000
        out.append(num)
    return out


def parse_salary(salary_raw: str):
    """
    Parse messy salary text.

    Returns dict: {min, max, avg, is_hourly, status}
      status in {'ok','missing','unparseable','out_of_range'}

    Decisions:
      - Hourly rates are annualized at 2080 h/yr and flagged is_hourly=1.
      - Bare numbers < 1000 are treated as $k (e.g. '90 - 120' -> 90k-120k).
      - 'Up to $X' sets max=X and estimates min=0.75*X, avg=0.875*X (documented).
      - 'around Nk' / 'Nk base' is a point estimate -> min=max=Nk, avg=Nk.
      - 'competitive'/'DOE'/empty -> missing/unparseable, numerics stay None.
      - Annual averages outside [$20k, $500k] are flagged out_of_range.
    """
    res = {"min": None, "max": None, "avg": None, "is_hourly": 0, "status": "missing"}
    if not salary_raw or not salary_raw.strip():
        return res

    text = salary_raw.strip()
    low = text.lower()
    if low in ("doe", "competitive", "salary competitive", "n/a", "tbd", "-"):
        res["status"] = "missing"
        return res

    is_hourly = bool(_HOURLY_RE.search(low))
    res["is_hourly"] = 1 if is_hourly else 0

    # Point estimate: "around 95k base", "approx. $90,000"
    m = re.search(r"(?:around|approx\.?|about|circa)\s*\$?([\d,]+)\s*([kK])?", low)
    if m and " - " not in text and "–" not in text:
        val = float(m.group(1).replace(",", ""))
        if m.group(2):
            val *= 1000
        elif val < 1000:
            val *= 1000
        if is_hourly:
            val *= _HOURS_PER_YEAR
        res.update(min=val, max=val, avg=val, status="ok")
        return _finalize(res)

    nums = _extract_numbers(text)
    if not nums:
        res["status"] = "unparseable"
        return res

    if is_hourly:
        vals = nums
        # If someone wrote hourly values >= 1000, assume already annualized-ish; else *2080
        vals = [v * _HOURS_PER_YEAR if v < 1000 else v for v in vals]
    else:
        vals = [v * 1000 if v < 1000 else v for v in nums]

    if len(vals) >= 2:
        lo, hi = min(vals[0], vals[1]), max(vals[0], vals[1])
        # Guard against trailing numbers (years, etc.) producing nonsense ranges
        if hi > lo * 4:
            lo, hi = sorted(vals)[:2]
        res["min"], res["max"] = lo, hi
        res["avg"] = (lo + hi) / 2
    else:
        v = vals[0]
        if re.search(r"\b(up to|maximum|max|upto|under|below)\b", low):
            res["max"] = v
            res["min"] = v * 0.75      # documented estimate
            res["avg"] = v * 0.875
        elif re.search(r"\b(from|starting at|minimum|min)\b", low):
            res["min"] = v
            res["max"] = v * 1.35
            res["avg"] = (res["min"] + res["max"]) / 2
        else:
            res["min"] = res["max"] = res["avg"] = v

    return _finalize(res)


def _finalize(res):
    if res["avg"] is None:
        res["status"] = "unparseable"
        return res
    if not res["is_hourly"] and not (_ANNUAL_MIN <= res["avg"] <= _ANNUAL_MAX):
        res["status"] = "out_of_range"
        return res
    res["status"] = "ok"
    return res


# ---------------------------------------------------------------------------
# Experience parsing
# ---------------------------------------------------------------------------

_EXP_RANGE_RE = re.compile(r"(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*years?", re.I)
_EXP_PLUS_RE = re.compile(r"(\d{1,2})\s*\+\s*years?", re.I)
_EXP_SINGLE_RE = re.compile(r"(\d{1,2})\s*years?", re.I)

_SENIOR_WORDS = ("senior", "sr.", "sr ", "lead", "principal", "staff", "manager", "head")
_ENTRY_WORDS = ("junior", "jr.", "jr ", "entry", "entry-level", "intern", "associate", "new grad")


def parse_experience(description: str, experience_text: str, title: str):
    """
    Returns dict: {min_years, max_years, years, level, status}
      level in {'Entry','Mid','Senior','Unspecified'}

    Decisions:
      - 'N-M years' -> min=N, max=M, years=midpoint.
      - 'N+ years'  -> min=N, max=N+3 (documented convention), years=N+1.5->int.
      - 'No experience necessary' -> 0-1 years, Entry.
      - Fallback to title/description seniority keywords when no number found.
    """
    res = {"min_years": None, "max_years": None, "years": None,
           "level": "Unspecified", "status": "missing"}

    text = f"{experience_text or ''} {description or ''}".lower()

    if re.search(r"no experience (necessary|required)", text):
        res.update(min_years=0, max_years=1, years=0, level="Entry", status="ok")
        return res

    m = _EXP_RANGE_RE.search(text)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        if hi < lo:
            lo, hi = hi, lo
        res.update(min_years=lo, max_years=hi, years=(lo + hi) // 2, status="ok")
    else:
        m = _EXP_PLUS_RE.search(text)
        if m:
            lo = int(m.group(1))
            res.update(min_years=lo, max_years=lo + 3, years=lo + 1, status="ok")
        else:
            m = _EXP_SINGLE_RE.search(text)
            if m:
                y = int(m.group(1))
                res.update(min_years=y, max_years=y + 2, years=y, status="ok")

    if res["status"] == "ok":
        y = res["years"]
        res["level"] = "Entry" if y <= 2 else ("Mid" if y <= 5 else "Senior")
        return res

    # Keyword fallback
    hay = f"{(title or '').lower()} {text}"
    if any(w in hay for w in _SENIOR_WORDS):
        res.update(min_years=5, max_years=10, years=7, level="Senior", status="inferred")
    elif any(w in hay for w in _ENTRY_WORDS):
        res.update(min_years=0, max_years=2, years=1, level="Entry", status="inferred")
    return res


# ---------------------------------------------------------------------------
# Skill extraction
# ---------------------------------------------------------------------------

# Canonical skill -> regex. Order matters only for readability.
SKILL_PATTERNS = {
    "SQL": r"\bsql\b",
    "Python": r"\bpython\b",
    "Excel": r"\bexcel\b|\bms\s*excel\b|\bmicrosoft\s*excel\b",
    "Tableau": r"\btableau\b",
    "Power BI": r"\bpower\s*bi\b|\bpowerbi\b|\bpbi\b",
    "Machine Learning": r"\bmachine\s*learning\b|\bml\b(?!\w)",
    "PostgreSQL": r"\bpostgresql\b|\bpostgres\b",
    "MySQL": r"\bmysql\b",
    "SQLite": r"\bsqlite\b",
    "MongoDB": r"\bmongodb\b|\bmongo\s*db\b",
    "pandas": r"\bpandas\b",
    "NumPy": r"\bnumpy\b|\bnum\s*py\b",
    "scikit-learn": r"\bscikit[\s-]?learn\b|\bsklearn\b",
    "TensorFlow": r"\btensorflow\b",
    "PyTorch": r"\bpytorch\b",
    "Deep Learning": r"\bdeep\s*learning\b",
    "NLP": r"\bnlp\b|\bnatural\s*language\s*processing\b",
    "Statistics": r"\bstatistics\b|\bstatistical\s+analysis\b|\bstat\b",
    "A/B Testing": r"\ba/b\s*testing\b|\bab\s*testing\b",
    "DAX": r"\bdax\b",
    "VBA": r"\bvba\b|\bvisual\s*basic\b",
    "dbt": r"\bdbt\b",
    "Snowflake": r"\bsnowflake\b",
    "BigQuery": r"\bbigquery\b|\bbig\s*query\b",
    "Apache Spark": r"\bspark\b|\bapache\s*spark\b",
    "Hadoop": r"\bhadoop\b",
    "Airflow": r"\bairflow\b|\bapache\s*airflow\b",
    "Docker": r"\bdocker\b",
    "AWS": r"\baws\b|\bamazon\s*web\s*services\b",
    "Azure": r"\bazure\b",
    "GCP": r"\bgcp\b|\bgoogle\s*cloud\b",
    "Git": r"\bgit\b",
    "JavaScript": r"\bjavascript\b|\bjs\b",
    "Qlik": r"\bqlik\b",
    "Looker": r"\blooker\b",
    "Alteryx": r"\balteryx\b",
    "PowerPoint": r"\bpowerpoint\b|\bms\s*ppt\b",
    "Word": r"\bms\s*word\b|\bmicrosoft\s*word\b",
    "SAS": r"\bsas\b",
    "Stata": r"\bstata\b",
    "R": r"\br\s+programming\b|\br\s+language\b|\brstudio\b",
}

_SKILL_REGEXES = {name: re.compile(pat, re.IGNORECASE) for name, pat in SKILL_PATTERNS.items()}


def extract_skills(*texts) -> list:
    """
    Return sorted list of canonical skill names found in the given texts.
    Canonicalization handles 'Postgres'->PostgreSQL, 'MS Excel'->Excel,
    'PowerBI'->Power BI, 'ML'->Machine Learning, etc.
    """
    blob = " ".join(t or "" for t in texts).lower()
    found = []
    for name, rx in _SKILL_REGEXES.items():
        if rx.search(blob):
            found.append(name)
    return sorted(found)
