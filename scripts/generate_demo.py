"""
End-to-end pipeline runner: mock server -> scraper -> ETL -> analytics -> predictor.

Run:  python scripts/generate_demo.py
"""

import os
import sys
import time
import threading
import socketserver
import urllib.request

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from mock_job_server import MockJobBoardHandler, PORT, JOB_POOL
from scraper import scrape_job_board, DB_PATH
from data_cleaning import run_cleaning_pipeline


def start_server_in_thread():
    class ReusableTCPServer(socketserver.TCPServer):
        allow_reuse_address = True

    try:
        httpd = ReusableTCPServer(("", PORT), MockJobBoardHandler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(f"[Demo] Mock job server on port {PORT} "
              f"({len(JOB_POOL)} listings).")
        return httpd
    except Exception as e:
        print(f"[Demo Error] Could not start mock server on port {PORT}: {e}")
        sys.exit(1)


def main():
    print("=" * 70)
    print("   MARKET INTELLIGENCE — END-TO-END PIPELINE DEMO")
    print("=" * 70)
    print("1. Start mock job portal (paginated HTML listings)")
    print("2. Scrape -> data/raw/jobs_raw_*.csv + staged_jobs table")
    print("3. ETL: dedupe, parse salary/experience/skills, validate, load")
    print("4. Run SQL analytics pack -> data/reports/sql/*.csv")
    print("5. Train salary predictor -> database/salary_model.json")
    print("=" * 70)

    httpd = start_server_in_thread()
    time.sleep(1)
    try:
        urllib.request.urlopen(f"http://localhost:{PORT}/health", timeout=5)
        print("[Demo] Mock server reachable.")
    except Exception as e:
        print(f"[Demo Error] Cannot reach mock server: {e}")
        httpd.shutdown()
        sys.exit(1)

    try:
        staged = scrape_job_board()
        if staged > 0:
            run_cleaning_pipeline()

            # SQL analytics pack
            try:
                from run_analytics import main as run_sql_pack
                run_sql_pack()
            except Exception as e:
                print(f"[Demo Warning] SQL analytics failed: {e}")

            # Salary model
            try:
                from salary_predictor import train_predictor
                train_predictor()
            except Exception as e:
                print(f"[Demo Warning] Predictor training failed: {e}")

            print("\n" + "=" * 70)
            print(" DEMO COMPLETE")
            print(f"  DB:        {DB_PATH}")
            print("  Raw CSV:   data/raw/jobs_raw_*.csv")
            print("  Clean CSV: data/processed/jobs_cleaned_latest.csv")
            print("  Reports:   data/reports/")
            print("\n  Dashboard:  python scripts/api_server.py  ->  http://localhost:8000")
            print("  Notebook:  analysis/EDA.ipynb")
            print("=" * 70)
        else:
            print("[Demo Error] Scraper staged 0 jobs.")
    finally:
        httpd.shutdown()
        print("[Demo] Mock server stopped.")


if __name__ == "__main__":
    main()
