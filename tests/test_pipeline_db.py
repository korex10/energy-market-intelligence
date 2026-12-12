"""End-to-end refreshes against a temp database: idempotency, revisions, quarantine, exports."""
import datetime as dt
import sqlite3

import pandas as pd
import pytest

from emi import db, metrics
from emi.http import HttpClient
from emi.pipeline import refresh
from conftest import FakeOpener

RUN = dt.date(2026, 11, 27)


def run(st, cfg, mode="sample", opener=None, **kw):
    http = HttpClient(1, 2, opener=opener or FakeOpener(router=lambda u: 503), sleep=lambda s: None)
    return refresh(mode, cfg=cfg, st=st, run_date=RUN, http=http, **kw)


def test_refresh_is_idempotent(st, cfg):
    r1 = run(st, cfg)
    r2 = run(st, cfg)
    assert r1["status"] == r2["status"] == "OK_WITH_WARNINGS"  # sample-data warnings
    assert r1["counts"]["inserted"] > 3000 and r2["counts"]["inserted"] == 0
    assert r2["counts"]["unchanged"] == r1["counts"]["inserted"]
    conn = sqlite3.connect(st.db_path)
    assert conn.execute("SELECT COUNT(*) FROM fact_price").fetchone()[0] == r1["counts"]["inserted"]
    assert conn.execute("SELECT COUNT(*) FROM etl_run WHERE status='OK_WITH_WARNINGS'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM fact_price f LEFT JOIN dim_date d USING(date_key) WHERE d.date_key IS NULL").fetchone()[0] == 0


def test_revision_is_updated_and_logged(st, cfg):
    run(st, cfg)
    conn = sqlite3.connect(st.db_path)
    conn.execute("UPDATE fact_price SET value = value + 1 WHERE series_id='wti' AND date_key='2026-11-24'")
    conn.commit()
    r = run(st, cfg)
    assert r["counts"]["updated"] == 1
    rev = conn.execute("SELECT old_value, new_value FROM fact_price_revision").fetchall()
    assert rev == [(83.24, 82.24)]


def test_failed_series_is_quarantined_and_blocks_report(st, cfg):
    # mirror returns a WTI file with a future date -> FAIL; others fall back to... mirror too
    def router(url):
        if "wti" in url:
            return b"Date,Price\n2026-11-20,80\n2027-01-05,81\n"
        return 503
    r = run(st, cfg, "auto", FakeOpener(router=router))
    assert r["status"] == "BLOCKED_BY_DQ" and r["report"] is None
    conn = sqlite3.connect(st.db_path)
    assert conn.execute("SELECT COUNT(*) FROM fact_price WHERE series_id='wti'").fetchone()[0] == 0
    assert conn.execute("SELECT loaded FROM source_extract WHERE series_id='wti'").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM etl_run").fetchone()[0] == "BLOCKED_BY_DQ"


def test_error_is_recorded_redacted(st, cfg, monkeypatch):
    from conftest import FAKE_KEY
    monkeypatch.setenv("EIA_API_KEY", FAKE_KEY)
    st2 = st.__class__(**{**st.__dict__, "eia_api_key": FAKE_KEY})
    with pytest.raises(Exception):
        run(st2, cfg, "api")
    err = sqlite3.connect(st.db_path).execute("SELECT status, error FROM etl_run").fetchone()
    assert err[0] == "ERROR" and FAKE_KEY not in err[1]


def test_sql_snapshot_reconciles_with_python(st, cfg):
    r = run(st, cfg)
    snap = r["snapshot"].set_index("series_id")
    for sid, m in r["metrics"].items():
        row = snap.loc[sid]
        assert row["last_date"] == m["last_date"]
        for sql_col, py in [("last_value", "last"), ("chg_1w_pct", "chg_1w_pct"), ("chg_1m_pct", "chg_1m_pct"),
                            ("chg_1y_pct", "chg_1y_pct"), ("high_52w", "high_52w"), ("low_52w", "low_52w"),
                            ("pos_in_52w_range_pct", "pos_in_52w_range_pct")]:
            assert row[sql_col] == pytest.approx(m[py], abs=1e-9), (sid, sql_col)


def test_known_values_from_sample(st, cfg):
    """Pinned against the 24 Nov 2026 snapshot (also the Power BI reconciliation targets)."""
    s = run(st, cfg)["snapshot"].set_index("series_id").round(1)
    assert s.loc["wti", ["last_value", "chg_1w_pct", "chg_1y_pct", "high_52w", "low_52w"]].tolist() == [82.2, -8.1, 39.1, 114.6, 55.4]
    assert s.loc["henry_hub", "pos_in_52w_range_pct"] == 3.1


def test_all_saved_queries_run(st, cfg):
    run(st, cfg)
    conn = db.connect(st.db_path)
    for name in db.list_queries():
        df = db.query(conn, name)
        assert len(df) > 0, name


def test_powerbi_exports_match_database(st, cfg):
    r = run(st, cfg)
    pbi = st.out_dir / "powerbi"
    conn = sqlite3.connect(st.db_path)
    fact = pd.read_csv(pbi / "fact_price.csv")
    assert len(fact) == conn.execute("SELECT COUNT(*) FROM fact_price").fetchone()[0]
    dd = pd.read_csv(pbi / "dim_date.csv")
    assert set(fact["date"]) <= set(dd["date"]) and dd["date"].is_unique
    assert set(fact["series_id"]) == set(pd.read_csv(pbi / "dim_series.csv")["series_id"])
    assert len(pd.read_csv(pbi / "reconciliation_targets.csv")) == 3
    rh = pd.read_csv(pbi / "run_history.csv")
    assert len(rh) == 1 and rh["status"].iloc[0] == r["status"]  # current run exported with its final status


def test_report_and_metrics_written(st, cfg):
    r = run(st, cfg, use_llm=False)
    html = open(r["report"], encoding="utf-8").read()
    assert "Key findings" in html and "Same months, different years" in html and "not live data" in html and "<svg" in html
    assert (st.out_dir / "latest_metrics.json").exists()


def test_comparison_points_and_unusualness():
    """Every change shows its comparison date and price; the 'how unusual' percentile is a valid share."""
    import numpy as np
    from emi import metrics
    d = pd.DataFrame({"date": pd.bdate_range("2023-01-02", "2026-11-24")})
    d["value"] = 50 + np.sin(np.arange(len(d)) / 15) * 5
    d.loc[d.index[-1], "value"] = 80.0  # a big final jump
    m = metrics.compute_metrics(d)
    assert m["prev_1w_date"] == "2026-11-17" and m["prev_1y_date"] <= "2025-11-24"
    assert abs(m["last"] - m["prev_1m"] - m["chg_1m_abs"]) < 1e-9
    assert abs((m["last"] / m["prev_1w"] - 1) * 100 - m["chg_1w_pct"]) < 1e-9
    assert m["chg_1m_pctile"] > 95 and 0 <= m["chg_1w_pctile"] <= 100


def test_seasonal_overlay_groups_by_year_and_month():
    from emi import metrics
    d = pd.DataFrame({"date": pd.to_datetime(["2025-01-02", "2025-01-03", "2026-01-02", "2026-02-02"]),
                      "value": [10.0, 20.0, 30.0, 40.0]})
    sm = metrics.seasonal_monthly(d, years=6)
    assert sm.set_index(["year", "month"])["avg"].to_dict() == {(2025, 1): 15.0, (2026, 1): 30.0, (2026, 2): 40.0}
