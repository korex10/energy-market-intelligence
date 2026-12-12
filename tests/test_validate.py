import datetime as dt

import numpy as np
import pandas as pd

from emi.ingest import Extract
from emi.validate import cross_checks, validate

S = {"id": "x", "plausible_range": [0, 100], "max_staleness_days": 10}
RUN = dt.date(2026, 11, 27)


def ex(df, source="mirror", ref=None, units=None):
    return Extract("x", source, df, "f", 0, "h", len(df), units, ref)


def frame(n=900, end="2026-11-24", v=50.0, drift=0.0):
    d = pd.bdate_range(end=end, periods=n)
    return pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "value": (v + drift * np.arange(n)).astype(str)})


def st(ch, part):
    return next(c["status"] for c in ch if part in c["check"])


def test_clean_series_has_no_failures():
    _, ch = validate(ex(frame()), S, RUN)
    assert not [c for c in ch if c["status"] != "PASS"]


def test_duplicates_fail():
    df = frame()
    _, ch = validate(ex(pd.concat([df, df.tail(1)])), S, RUN)
    assert st(ch, "duplicate") == "FAIL"


def test_stale_fails():
    _, ch = validate(ex(frame(end="2026-10-01")), S, RUN)
    assert st(ch, "fresh") == "FAIL"


def test_sample_freshness_uses_snapshot_date_and_warns():
    _, ch = validate(ex(frame(end="2026-10-01"), "sample", "2026-10-02"), S, dt.date(2027, 6, 1))
    assert st(ch, "fresh") == "PASS" and st(ch, "bundled sample") == "WARN"


def test_future_dates_fail():
    _, ch = validate(ex(frame(end="2026-12-15")), S, RUN)
    assert st(ch, "future") == "FAIL"


def test_out_of_range_fails_negative_warns():
    df = frame()
    df.loc[10, "value"] = "-5"
    _, ch = validate(ex(df), S, RUN)
    assert st(ch, "plausible range") == "FAIL" and st(ch, "negative") == "WARN"


def test_gap_fails():
    df = frame()
    _, ch = validate(ex(df.drop(df.index[-60:-45])), S, RUN)
    assert st(ch, "gap") == "FAIL"


def test_few_blanks_warn_many_fail():
    df = frame()
    df.loc[[5, 6], "value"] = ""
    _, ch = validate(ex(df), S, RUN)
    assert st(ch, "numeric") == "WARN"
    df.loc[0:200, "value"] = "."
    _, ch = validate(ex(df), S, RUN)
    assert st(ch, "numeric") == "FAIL"


def test_api_units_checked():
    s = {**S, "eia": {"units": "$/BBL"}}
    _, ch = validate(ex(frame(), "api", units="$/GAL"), s, RUN)
    assert st(ch, "units") == "FAIL"


def test_empty_extract_fails():
    _, ch = validate(ex(pd.DataFrame({"date": [], "value": []})), S, RUN)
    assert st(ch, "non-empty") == "FAIL"


def test_spread_cross_check():
    d = pd.bdate_range(end="2026-11-24", periods=100)
    b = pd.DataFrame({"date": d, "value": 90.0})
    w = pd.DataFrame({"date": d, "value": 50.0})
    assert cross_checks({"brent": b, "wti": w})[0]["status"] == "WARN"  # $40 spread
    w["value"] = 85.0
    assert cross_checks({"brent": b, "wti": w})[0]["status"] == "PASS"
