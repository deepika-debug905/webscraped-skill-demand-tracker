"""
Data Cleaning entry point (backwards-compatible wrapper).

The real ETL implementation lives in the `etl/` package:
    etl/parsers.py    - pure parsing/normalization functions
    etl/quality.py    - before/after data quality assessment
    etl/pipeline.py   - orchestration, validation, DB load, CSV exports

Run:  python scripts/data_cleaning.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.pipeline import run_etl


def run_cleaning_pipeline():
    """Compatibility shim used by scripts/generate_demo.py."""
    return run_etl()


if __name__ == "__main__":
    run_cleaning_pipeline()
