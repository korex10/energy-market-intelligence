"""Metrics computed in Python from validated frames.

The SQL query sql/queries/latest_snapshot.sql and the DAX measures implement the same
definitions; tests reconcile Python vs SQL, and the Power BI guide reconciles DAX vs SQL.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def value_on_or_before(s: pd.Series, when: pd.Timestamp) -> float | None:
    sub = s[s.index <= when]
    return float(sub.iloc[-1]) if len(sub) else None


def point_on_or_before(s: pd.Series, when: pd.Timestamp) -> tuple[str | None, float | None]:
    """(date, value) of the last observation on or before `when`: the comparison point for a change."""
    sub = s[s.index <= when]
    return (str(sub.index[-1].date()), float(sub.iloc[-1])) if len(sub) else (None, None)


def change_percentile(s: pd.Series, days: int, current_pct: float | None) -> float | None:
    """Share (%) of all historical `days`-calendar-day changes that were smaller in size than the current one.

    Each trading day is compared with the close on or before `days` calendar days earlier,
    the same rule as the headline change. 95 means the current move is larger than 95% of past moves.
    """
    if current_pct is None or len(s) < 60:
        return None
    prior = s.copy()
    prior.index = prior.index + pd.Timedelta(days=days)
    hist = pd.merge_asof(s.rename("now").to_frame(), prior.rename("then").to_frame(),
                         left_index=True, right_index=True, direction="backward").dropna()
    hist = hist[(hist["then"] > 0) & (hist["now"] > 0)]  # skip the negative-price episode
    if hist.empty:
        return None
    moves = (hist["now"] / hist["then"] - 1).abs() * 100
    return float((moves < abs(current_pct)).mean() * 100)


def pct(a, b):
    return None if a is None or b in (None, 0) else (a / b - 1) * 100


def compute_metrics(df: pd.DataFrame, z_threshold: float = 2.5) -> dict:
    s = df.set_index("date")["value"].sort_index()
    last_date = s.index.max()
    last = float(s.iloc[-1])
    w_date, w = point_on_or_before(s, last_date - pd.Timedelta(days=7))
    m_date, m = point_on_or_before(s, last_date - pd.Timedelta(days=30))
    y_date, y = point_on_or_before(s, last_date - pd.Timedelta(days=365))
    yr = s[s.index > last_date - pd.Timedelta(days=365)]
    pos = s[s > 0]  # log returns need positive prices (WTI was negative on 20 Apr 2020)
    ret = np.log(pos).diff().dropna()
    vol20 = float(ret.iloc[-20:].std() * np.sqrt(252) * 100) if len(ret) >= 20 else None
    vol1y = float(ret.iloc[-252:].std() * np.sqrt(252) * 100) if len(ret) >= 20 else None
    base = ret.iloc[-271:-21] if len(ret) > 271 else ret.iloc[:-21]
    mu, sd = (float(base.mean()), float(base.std())) if len(base) > 20 else (0.0, 0.0)
    recent = ret.iloc[-21:]
    z = (recent - mu) / sd if sd > 0 else recent * 0
    anomalies = [{"date": str(d.date()), "return_pct": round(float(np.expm1(r)) * 100, 2), "z": round(float(zz), 2)}
                 for d, r, zz in zip(recent.index, recent.values, z.values) if abs(zz) >= z_threshold]
    return {
        "first_date": str(s.index.min().date()), "last_date": str(last_date.date()), "last": last,
        "chg_1w_pct": pct(last, w), "chg_1m_pct": pct(last, m), "chg_1y_pct": pct(last, y),
        # comparison points behind each change, so readers see "then" and "now" side by side
        "prev_1w": w, "prev_1w_date": w_date, "prev_1m": m, "prev_1m_date": m_date, "prev_1y": y, "prev_1y_date": y_date,
        "chg_1w_abs": None if w is None else last - w, "chg_1m_abs": None if m is None else last - m,
        "chg_1y_abs": None if y is None else last - y,
        "chg_1w_pctile": change_percentile(s, 7, pct(last, w)),
        "chg_1m_pctile": change_percentile(s, 30, pct(last, m)),
        "high_52w": float(yr.max()), "high_52w_date": str(yr.idxmax().date()),
        "low_52w": float(yr.min()), "low_52w_date": str(yr.idxmin().date()),
        "pos_in_52w_range_pct": (last - yr.min()) / (yr.max() - yr.min()) * 100 if yr.max() > yr.min() else None,
        "vol20_ann_pct": vol20, "vol_1y_ann_pct": vol1y,
        "anomalies_21d": anomalies, "obs_52w": int(len(yr)),
    }


def spread_stats(frames: dict[str, pd.DataFrame]) -> dict | None:
    if not {"brent", "wti"} <= frames.keys():
        return None
    m = frames["brent"].merge(frames["wti"], on="date", suffixes=("_b", "_w"))
    if m.empty:
        return None
    m["spread"] = m["value_b"] - m["value_w"]
    last_d = m["date"].max()
    yr = m[m["date"] > last_d - pd.Timedelta(days=365)]
    return {"last_date": str(last_d.date()), "last": float(m["spread"].iloc[-1]),
            "avg_1y": float(yr["spread"].mean()), "min_1y": float(yr["spread"].min()),
            "max_1y": float(yr["spread"].max())}


def seasonal_monthly(df: pd.DataFrame, years: int = 6) -> pd.DataFrame:
    """Monthly average price by calendar year for the last `years` years (for the year-over-year overlay chart).

    Columns: year, month (1-12), avg, days. The latest month of the current year may be partial.
    """
    d = df.copy()
    d["year"], d["month"] = d["date"].dt.year, d["date"].dt.month
    last_year = int(d["year"].max())
    d = d[d["year"] > last_year - years]
    return d.groupby(["year", "month"], as_index=False).agg(avg=("value", "mean"), days=("value", "size"))


def monthly_average(df: pd.DataFrame) -> pd.DataFrame:
    d = df.set_index("date")["value"].resample("MS").mean().dropna()
    return d.rename("value").reset_index()
