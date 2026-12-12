"""Data-quality gate. Each check returns PASS / WARN / FAIL.

A series with any FAIL is quarantined: it is not loaded into the database and the run
status becomes BLOCKED_BY_DQ, so no report or insight is produced from bad data.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from .ingest import Extract


def validate(ex: Extract, s: dict, run_date: dt.date) -> tuple[pd.DataFrame, list[dict]]:
    df = ex.frame
    checks: list[dict] = []

    def add(name, ok, detail, severity="FAIL"):
        checks.append({"series": s["id"], "check": name, "status": "PASS" if ok else severity, "detail": str(detail)})

    add("schema: columns date,value", list(df.columns[:2]) == ["date", "value"], f"columns={list(df.columns)}")
    add("non-empty extract", len(df) > 0, f"{len(df)} rows")
    if len(df) == 0:
        return pd.DataFrame(columns=["date", "value"]), checks

    exp_units = (s.get("eia") or {}).get("units")
    if ex.source == "api" and exp_units:
        add(f"units = {exp_units}", (ex.units or "").upper() == exp_units.upper(), f"API units={ex.units}")

    dates = pd.to_datetime(df["date"], errors="coerce", format="mixed")
    vals = pd.to_numeric(df["value"], errors="coerce")
    bad_dates, bad_vals = int(dates.isna().sum()), int(vals.isna().sum())
    add("dates parse", bad_dates == 0, f"{bad_dates} unparseable")
    # EIA marks some non-trading days blank; tolerate a few, drop them
    add("values numeric / non-null", bad_vals == 0, f"{bad_vals} null/non-numeric (dropped)",
        "WARN" if bad_vals <= max(5, 0.001 * len(df)) else "FAIL")
    clean = pd.DataFrame({"date": dates, "value": vals}).dropna().sort_values("date")
    dups = int(clean["date"].duplicated().sum())
    add("no duplicate dates", dups == 0, f"{dups} duplicates")
    clean = clean.drop_duplicates("date", keep="last").reset_index(drop=True)
    if clean.empty:
        add("rows remain after cleaning", False, "0 rows")
        return clean, checks

    ref = dt.date.fromisoformat(ex.reference_date) if ex.reference_date else run_date
    future = int((clean["date"].dt.date > run_date).sum())
    add("no future dates", future == 0, f"{future} rows after run date {run_date}")
    lo, hi = s["plausible_range"]
    out_rng = clean[(clean["value"] < lo) | (clean["value"] > hi)]
    add(f"values within plausible range [{lo}, {hi}]", out_rng.empty, f"{len(out_rng)} outside range")
    neg = clean[clean["value"] < 0]
    add("no negative prices", neg.empty,
        "none" if neg.empty else f"{len(neg)} negative (e.g. {neg.iloc[0]['date'].date()} = {neg.iloc[0]['value']}); "
                                 "real historical event (WTI, 20 Apr 2020), kept", "WARN")
    last = clean["date"].max().date()
    age = (ref - last).days
    add(f"fresh: last obs <= {s['max_staleness_days']} days before {'sample as-of' if ex.reference_date else 'run date'}",
        age <= s["max_staleness_days"], f"last={last} ({age} days)")
    if ex.source == "sample":
        add("live source (not bundled sample)", False, f"bundled sample snapshot as of {ex.reference_date}; not live data", "WARN")
    recent = clean[clean["date"] >= pd.Timestamp(last) - pd.Timedelta(days=730)]
    max_gap = int(recent["date"].diff().dt.days.max()) if len(recent) > 1 else 0
    add("no gap > 7 calendar days (last 2y)", max_gap <= 7, f"max gap {max_gap} days")
    add("enough history (>= 2 years)", (clean["date"].max() - clean["date"].min()).days >= 730,
        f"{clean['date'].min().date()} to {last}")
    return clean, checks


def cross_checks(frames: dict[str, pd.DataFrame], band: tuple[float, float] = (-5, 25)) -> list[dict]:
    """Reconciliation between related series (business logic, not just schema)."""
    out = []
    if {"brent", "wti"} <= frames.keys():
        m = frames["brent"].merge(frames["wti"], on="date", suffixes=("_b", "_w"))
        m = m[m["date"] >= m["date"].max() - pd.Timedelta(days=90)]
        sp = m["value_b"] - m["value_w"]
        lo, hi = band
        ok = bool(len(sp)) and bool(sp.between(lo, hi).all())
        out.append({"series": "brent-wti", "check": f"Brent-WTI spread within [{lo}, {hi}] $/bbl (last 90d)",
                    "status": "PASS" if ok else "WARN",
                    "detail": f"spread {sp.min():.2f} to {sp.max():.2f} over {len(sp)} common days" if len(sp) else "no overlap"})
        shared = len(m)
        out.append({"series": "brent-wti", "check": "common trading days (last 90d) >= 40",
                    "status": "PASS" if shared >= 40 else "WARN", "detail": f"{shared} common days"})
    return out
