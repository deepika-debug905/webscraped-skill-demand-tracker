"""Unit tests for etl/parsers.py — pure functions, no DB required."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.parsers import (parse_company_info, normalize_location, normalize_title,
                         normalize_employment_type, parse_salary, parse_experience,
                         extract_skills)


# --- company -------------------------------------------------------------
def test_parse_company_with_industry():
    name, ind = parse_company_info("FinanceCorp (Industry: Finance)")
    assert name == "FinanceCorp" and ind == "Finance"


def test_parse_company_missing_suffix():
    name, ind = parse_company_info("Acme Corp")
    assert name == "Acme Corp" and ind == "Unspecified"


def test_parse_company_empty():
    assert parse_company_info("")[0] == "Unknown"


# --- location --------------------------------------------------------------
def test_normalize_location_alias():
    assert normalize_location("New York") == "New York, NY"
    assert normalize_location("san francisco, ca") == "San Francisco, CA"
    assert normalize_location("Remote - US") == "Remote"


def test_normalize_location_empty():
    assert normalize_location("") == "Unknown"
    assert normalize_location(None) == "Unknown"


# --- title -----------------------------------------------------------------
def test_normalize_title_casing():
    assert normalize_title("DATA ANALYST") == "Data Analyst"
    assert normalize_title("sr. data analyst") == "Senior Data Analyst"
    assert normalize_title("Reporting Analyst (Excel & SQL)") == \
        "Reporting Analyst (Excel & SQL)"


# --- employment ------------------------------------------------------------
def test_normalize_employment():
    assert normalize_employment_type("Full Time") == "Full-time"
    assert normalize_employment_type("Contract-to-hire") == "Contract"
    assert normalize_employment_type("Part-time") == "Part-time"
    assert normalize_employment_type("") == "Unknown"


# --- salary -----------------------------------------------------------------
def test_salary_range_dollars():
    r = parse_salary("$63,000 - $94,000 USD per annum")
    assert r["status"] == "ok" and r["min"] == 63000 and r["max"] == 94000


def test_salary_k_suffix():
    r = parse_salary("76k - 114k")
    assert r["status"] == "ok" and r["min"] == 76000 and r["max"] == 114000


def test_salary_bare_numbers():
    r = parse_salary("90 - 120")
    assert r["status"] == "ok" and r["min"] == 90000 and r["max"] == 120000


def test_salary_up_to():
    r = parse_salary("Up to $118,000 annually")
    assert r["status"] == "ok" and r["max"] == 118000 and r["min"] < r["max"]


def test_salary_hourly_annualized():
    r = parse_salary("$42 - $55 per hour")
    assert r["is_hourly"] == 1 and r["avg"] > 80000


def test_salary_missing_values():
    for s in ["", "DOE", "Salary competitive", "Competitive"]:
        assert parse_salary(s)["status"] in ("missing", "unparseable")


def test_salary_point_estimate():
    r = parse_salary("Competitive package, around 106k base")
    assert r["status"] == "ok" and r["avg"] == 106000


def test_salary_out_of_range():
    assert parse_salary("$5 - $9 per year")["status"] == "out_of_range"


# --- experience ------------------------------------------------------------
def test_experience_range():
    e = parse_experience("Requires 2-4 years of experience.", "", "Data Analyst")
    assert e["min_years"] == 2 and e["max_years"] == 4 and e["years"] == 3
    assert e["level"] == "Mid"


def test_experience_plus():
    e = parse_experience("5+ years of experience required", "", "Analyst")
    assert e["min_years"] == 5 and e["level"] in ("Mid", "Senior")


def test_experience_no_experience():
    e = parse_experience("No experience necessary - training provided.", "", "Junior Analyst")
    assert e["level"] == "Entry" and e["min_years"] == 0


def test_experience_keyword_fallback():
    e = parse_experience("Join our team.", "", "Senior Data Analyst")
    assert e["level"] == "Senior"


def test_experience_missing():
    e = parse_experience("Generic description.", "", "Analyst")
    assert e["level"] == "Unspecified"


# --- skills ----------------------------------------------------------------
def test_extract_skills_canonical():
    skills = extract_skills("We need SQL, Python, MS Excel and Postgres experience")
    assert "SQL" in skills and "Python" in skills and "Excel" in skills
    assert "PostgreSQL" in skills


def test_extract_skills_powerbi_variants():
    for text in ["Power BI dashboards", "powerbi reports", "PBI experience"]:
        assert "Power BI" in extract_skills(text)


def test_extract_skills_ml():
    assert "Machine Learning" in extract_skills("machine learning models")
    assert "Machine Learning" in extract_skills("ML pipelines")


def test_extract_skills_none():
    assert extract_skills("lorem ipsum dolor sit amet") == []
