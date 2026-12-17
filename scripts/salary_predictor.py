"""
Salary predictor — pure-Python multiple linear regression trained on the
cleaned jobs table (jobs + job_skills). Exports weights as JSON (backend)
and JS (offline fallback).

Run:  python scripts/salary_predictor.py
"""

import json
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "database", "job_market.db")
MODEL_JSON_PATH = os.path.join(BASE_DIR, "database", "salary_model.json")
MODEL_JS_PATH = os.path.join(BASE_DIR, "dashboard", "salary_model.js")

# Skills used as model features (canonical names from etl/parsers.py)
SKILLS = ["SQL", "Python", "Excel", "Tableau", "Power BI",
          "Machine Learning", "PostgreSQL", "pandas"]

MIN_SAMPLES = 30


def train_predictor():
    print("=" * 55)
    print("      TRAINING SALARY PREDICTOR (OLS via Gradient Descent)")
    print("=" * 55)

    if not os.path.exists(DB_PATH):
        print("[ML] No database found — skipping training.")
        return None

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT j.job_id, j.salary_avg, j.experience_years
        FROM jobs j WHERE j.salary_avg IS NOT NULL
          AND j.experience_years IS NOT NULL""")
    rows = cur.fetchall()

    if len(rows) < MIN_SAMPLES:
        print(f"[ML] Only {len(rows)} usable samples (<{MIN_SAMPLES}). Skipping.")
        conn.close()
        return None

    X, y = [], []
    for job_id, sal, exp in rows:
        cur.execute("SELECT s.name FROM job_skills js JOIN skills s "
                    "ON js.skill_id=s.skill_id WHERE js.job_id=?", (job_id,))
        have = {r[0] for r in cur.fetchall()}
        X.append([1.0, float(exp) / 10.0] +
                 [1.0 if s in have else 0.0 for s in SKILLS])
        y.append(float(sal) / 1000.0)   # work in $k for stable convergence
    conn.close()

    n, d = len(X), len(X[0])
    w = [0.0] * d
    lr, epochs = 0.05, 4000
    for epoch in range(epochs):
        errors = [sum(X[i][j] * w[j] for j in range(d)) - y[i] for i in range(n)]
        grads = [sum(errors[i] * X[i][j] for i in range(n)) / n for j in range(d)]
        for j in range(d):
            w[j] -= lr * grads[j]
        if epoch in (0, 1999, 3999):
            mse = sum(e * e for e in errors) / n
            print(f"[ML] Epoch {epoch+1}/{epochs} | MSE: {mse:.4f}")

    model = {"intercept": round(w[0] * 1000, 2),
             "experience_year_value": round(w[1] * 100, 2)}
    for i, s in enumerate(SKILLS):
        model[s] = round(w[i + 2] * 1000, 2)

    print(f"[ML] Trained on {n} jobs. Intercept ${model['intercept']:,.0f}, "
          f"+${model['experience_year_value']:,.0f}/yr")

    os.makedirs(os.path.dirname(MODEL_JSON_PATH), exist_ok=True)
    with open(MODEL_JSON_PATH, "w") as f:
        json.dump(model, f, indent=2)
    with open(MODEL_JS_PATH, "w") as f:
        f.write("// Auto-generated regression weights\nconst MODEL_WEIGHTS = "
                + json.dumps(model, indent=2) + ";")
    print(f"[ML] Weights -> {MODEL_JSON_PATH}")
    return model


if __name__ == "__main__":
    train_predictor()
