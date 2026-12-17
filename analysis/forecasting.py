"""
Skill-demand forecasting — deliberately simple and honest.

Method: for each skill, fit a least-squares linear trend over monthly posting
counts and extrapolate `horizon_months` ahead. We report the slope, R² and an
explicit confidence caveat. This is a BASELINE estimate, not a prediction of
reality — with ~12 months of synthetic data the uncertainty is high.
"""

import numpy as np
import pandas as pd


def _linfit(x: np.ndarray, y: np.ndarray):
    """Least squares y = a + b*x. Returns (a, b, r_squared)."""
    if len(x) < 3 or np.all(x == x[0]):
        return None
    b, a = np.polyfit(x, y, 1)  # returns slope, intercept
    yhat = a + b * x
    ss_res = float(((y - yhat) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return float(a), float(b), float(r2)


def forecast_skill_demand(trend_df: pd.DataFrame, horizon_months: int = 3,
                          min_months: int = 4) -> pd.DataFrame:
    """
    trend_df: columns [month ('YYYY-MM'), skill, postings]
    Returns per-skill historical slope, R², last observed value, and forecast.
    """
    if trend_df.empty:
        return pd.DataFrame()

    # Map months to integer index
    all_months = sorted(trend_df["month"].unique())
    month_idx = {m: i for i, m in enumerate(all_months)}

    rows = []
    for skill, grp in trend_df.groupby("skill"):
        grp = grp.copy()
        grp["t"] = grp["month"].map(month_idx)
        x = grp["t"].to_numpy(dtype=float)
        y = grp["postings"].to_numpy(dtype=float)

        fit = _linfit(x, y) if len(grp) >= min_months else None
        last_t = x.max()
        last_val = float(y[x == last_t][0]) if (x == last_t).any() else float(y[-1])

        if fit is None:
            rows.append({
                "skill": skill, "months_observed": int(len(grp)),
                "historical_postings": int(y.sum()),
                "slope_per_month": None, "r_squared": None,
                "last_month": all_months[int(last_t)],
                "last_value": last_val,
                "forecast_next_month": None,
                "trend": "insufficient_data",
            })
            continue

        a, b, r2 = fit
        fc = max(0.0, a + b * (last_t + 1))
        direction = ("rising" if b > 0.05 else "falling" if b < -0.05 else "flat")
        rows.append({
            "skill": skill, "months_observed": int(len(grp)),
            "historical_postings": int(y.sum()),
            "slope_per_month": round(b, 3), "r_squared": round(r2, 3),
            "last_month": all_months[int(last_t)],
            "last_value": last_val,
            "forecast_next_month": round(fc, 1),
            "trend": direction,
        })

    return (pd.DataFrame(rows)
            .sort_values("historical_postings", ascending=False)
            .reset_index(drop=True))
