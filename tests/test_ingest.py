import json

import pytest

from emi import ingest
from emi.http import FetchError, HttpClient
from conftest import FAKE_KEY, FakeOpener, eia_page


def http(op):
    return HttpClient(timeout_s=1, max_attempts=2, opener=op, sleep=lambda s: None)


def test_eia_pagination_and_string_values(cfg, tmp_path):
    s = cfg["series"][0]
    rows = [(f"2026-01-{d:02d}", 70 + d) for d in range(1, 11)]
    op = FakeOpener([eia_page("RWTC", rows[:6], total=10), eia_page("RWTC", rows[6:], total=10)])
    ex = ingest.from_api(s, ingest.EIAClient(FAKE_KEY, http(op)), tmp_path, "t", "2015-01-01")
    assert ex.source == "api" and ex.rows == 10 and ex.units == "$/BBL"
    assert ex.frame["value"].tolist()[0] == "71"  # raw strings kept; validation coerces
    assert "offset=0" in op.urls[0] and "offset=6" in op.urls[1]
    assert "facets[series][]=RWTC" in op.urls[0] and "start=2015-01-01" in op.urls[0]
    raw = (tmp_path / ex.raw_file).read_text()
    assert FAKE_KEY not in raw and json.loads(raw)["series"] == "RWTC"


def test_eia_incomplete_pagination_fails(cfg, tmp_path):
    op = FakeOpener([eia_page("RWTC", [("2026-01-01", 1)], total=3), eia_page("RWTC", [], total=3)])
    with pytest.raises(FetchError, match="incomplete"):
        ingest.from_api(cfg["series"][0], ingest.EIAClient(FAKE_KEY, http(op)), tmp_path, "t", None)


def test_eia_wrong_series_rejected(cfg, tmp_path):
    op = FakeOpener([eia_page("RBRTE", [("2026-01-01", 1)])])
    with pytest.raises(FetchError, match="unexpected series"):
        ingest.from_api(cfg["series"][0], ingest.EIAClient(FAKE_KEY, http(op)), tmp_path, "t", None)


def test_eia_error_body_raises(cfg, tmp_path):
    op = FakeOpener([{"error": "API_KEY_INVALID", "code": 403}])
    with pytest.raises(FetchError, match="API_KEY_INVALID"):
        ingest.from_api(cfg["series"][0], ingest.EIAClient(FAKE_KEY, http(op)), tmp_path, "t", None)


def test_auto_without_key_uses_mirror(cfg, st):
    op = FakeOpener([b"Date,Price\n2026-11-20,80.1\n2026-11-21,81.2\n"])
    ex = ingest.extract(cfg["series"][0], "auto", http=http(op), api_key=None, raw_dir=st.raw_dir,
                        sample_dir=st.sample_dir, stamp="t")
    assert ex.source == "mirror" and ex.rows == 2
    assert ex.attempts[0]["error"].startswith("skipped")


def test_auto_falls_back_api_to_mirror_to_sample(cfg, st):
    op = FakeOpener(router=lambda url: 503)  # everything down
    ex = ingest.extract(cfg["series"][0], "auto", http=http(op), api_key=FAKE_KEY, raw_dir=st.raw_dir,
                        sample_dir=st.sample_dir, stamp="t")
    assert ex.source == "sample" and ex.reference_date == "2026-11-24"
    assert [a["source"] for a in ex.attempts] == ["api", "mirror", "sample"]
    assert all(FAKE_KEY not in json.dumps(a) for a in ex.attempts)


def test_explicit_api_mode_without_key_is_clear_error(cfg, st):
    with pytest.raises(FetchError, match="EIA_API_KEY not set"):
        ingest.extract(cfg["series"][0], "api", http=http(FakeOpener()), api_key=None, raw_dir=st.raw_dir,
                       sample_dir=st.sample_dir, stamp="t")


def test_sample_checksum_enforced(cfg, tmp_path):
    import shutil
    d = tmp_path / "sample"
    shutil.copytree(ingest.Path(__file__).resolve().parent.parent / "data" / "sample", d)
    (d / "wti.csv").write_text("period,value\n2026-01-01,1\n")
    with pytest.raises(FetchError, match="checksum"):
        ingest.from_sample(cfg["series"][0], d)
