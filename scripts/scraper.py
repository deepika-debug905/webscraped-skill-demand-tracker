"""
Job Board Scraper
=================
Crawls the mock job board (scripts/mock_job_server.py) using Requests and
BeautifulSoup, with:
  - pagination support
  - realistic request headers + random delays
  - HTTP error handling and missing-field tolerance
  - deduplication across pages
  - raw CSV export to data/raw/ (kept separate from cleaned data)
  - a run log written to data/raw/scraper.log

Raw scraped records are also staged into SQLite (staged_jobs table) for the
ETL pipeline.
"""

import csv
import hashlib
import logging
import os
import random
import sqlite3
import sys
import time
from datetime import datetime

import requests
from bs4 import BeautifulSoup

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "database", "job_market.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
LOG_PATH = os.path.join(RAW_DIR, "scraper.log")

BASE_URL = "http://localhost:8765/jobs"
PAGE_SIZE_HINT = 12
MAX_PAGES = 100  # safety bound

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

FIELD_COLUMNS = [
    "title", "company", "location", "employment_type", "posted_date",
    "job_category", "experience_text", "salary_raw", "description_raw",
]


def _setup_logging():
    os.makedirs(RAW_DIR, exist_ok=True)
    logger = logging.getLogger("scraper")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def _record_hash(job: dict) -> str:
    key = "|".join(str(job.get(c, "")) for c in FIELD_COLUMNS)
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def _text(el) -> str:
    """Safely extract stripped text from a BeautifulSoup element."""
    return el.get_text(" ", strip=True) if el else ""


def parse_job_card(card) -> dict:
    """Extract fields from a single .job-card element. Missing fields -> ''."""
    def find_text(selector):
        el = card.select_one(selector)
        return _text(el)

    # meta spans: "Location: X", "Type: Y", "Posted: Z", "Category: W"
    def meta_value(cls):
        el = card.select_one(f"span.{cls}")
        txt = _text(el)
        return txt.split(":", 1)[1].strip() if ":" in txt else txt

    return {
        "title": find_text("h2.job-title"),
        "company": find_text("p.company-info"),
        "location": meta_value("location"),
        "employment_type": meta_value("employment-type"),
        "posted_date": meta_value("posted-date"),
        "job_category": meta_value("job-category"),
        "experience_text": find_text("p.experience"),
        "salary_raw": _text(card.select_one("span.salary-text")),
        "description_raw": _text(card.select_one("div.description")),
    }


def fetch_page(session: requests.Session, page: int, logger) -> list:
    url = f"{BASE_URL}?page={page}"
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        time.sleep(random.uniform(0.4, 1.2))  # polite delay
        resp = session.get(url, headers=headers, timeout=15)
        if resp.status_code == 404:
            logger.info(f"Page {page}: HTTP 404 -> end of listings")
            return []
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.error(f"Page {page}: request failed -> {exc}")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    cards = soup.select("div.job-card")
    jobs = []
    for card in cards:
        job = parse_job_card(card)
        if job["title"] or job["company"]:
            jobs.append(job)
    logger.info(f"Page {page}: parsed {len(jobs)} job cards")
    return jobs


def init_db():
    """Create DB schema if needed; clear unprocessed staging rows."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='staged_jobs'")
    if not cur.fetchone():
        if os.path.exists(SCHEMA_PATH):
            with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
                cur.executescript(f.read())
            conn.commit()
    else:
        cur.execute("DELETE FROM staged_jobs WHERE is_processed = 0")
        conn.commit()
    conn.close()


def save_raw_csv(jobs: list, path: str):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_COLUMNS)
        writer.writeheader()
        writer.writerows(jobs)


def stage_jobs(jobs: list) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    inserted = 0
    for job in jobs:
        try:
            cur.execute(
                """INSERT INTO staged_jobs
                   (title, company, location, employment_type, posted_date,
                    job_category, experience_text, salary_raw, description_raw)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                tuple(job.get(c, "") for c in FIELD_COLUMNS),
            )
            inserted += 1
        except sqlite3.Error as exc:
            logger_error = f"staging insert failed: {exc}"
            print(f"[DB Error] {logger_error}")
    conn.commit()
    conn.close()
    return inserted


def scrape_job_board():
    logger = _setup_logging()
    logger.info("=" * 55)
    logger.info("STARTING JOB MARKET SCRAPER")
    logger.info(f"Target: {BASE_URL} | DB: {DB_PATH}")
    logger.info("=" * 55)

    init_db()

    session = requests.Session()
    seen_hashes = set()
    all_jobs, staged_total = [], 0
    page = 1

    while page <= MAX_PAGES:
        jobs = fetch_page(session, page, logger)
        if not jobs:
            break
        new_jobs = []
        for job in jobs:
            h = _record_hash(job)
            if h in seen_hashes:
                logger.info(f"Page {page}: duplicate listing skipped "
                            f"({job['title']} @ {job['company']})")
                continue
            seen_hashes.add(h)
            new_jobs.append(job)
        if new_jobs:
            all_jobs.extend(new_jobs)
            staged_total += stage_jobs(new_jobs)
        page += 1

    # Persist raw scrape as CSV (immutable snapshot)
    os.makedirs(RAW_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(RAW_DIR, f"jobs_raw_{ts}.csv")
    save_raw_csv(all_jobs, csv_path)

    logger.info("-" * 55)
    logger.info(f"SCRAPING COMPLETE | unique listings: {len(all_jobs)} | "
                f"staged: {staged_total} | raw CSV: {csv_path}")
    return staged_total


if __name__ == "__main__":
    scrape_job_board()
