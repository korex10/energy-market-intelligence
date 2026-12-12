import urllib.error

import pytest

from emi.http import FetchError, HttpClient, build_url
from conftest import FAKE_KEY, FakeOpener


def client(opener, attempts=3):
    sleeps = []
    return HttpClient(timeout_s=1, max_attempts=attempts, backoff_s=1, opener=opener, sleep=sleeps.append), sleeps


def test_retries_5xx_then_succeeds():
    op = FakeOpener([503, 502, b"ok"])
    c, sleeps = client(op)
    assert c.get_bytes("https://x/y") == b"ok"
    assert len(op.urls) == 3 and len(sleeps) == 2
    assert sleeps[1] > sleeps[0]  # exponential backoff


def test_honours_retry_after_on_429():
    op = FakeOpener([(429, {"Retry-After": "7"}), b"ok"])
    c, sleeps = client(op)
    c.get_bytes("https://x")
    assert 7 <= sleeps[0] < 8


def test_4xx_fails_fast_without_retry():
    op = FakeOpener([403, b"never"])
    c, sleeps = client(op)
    with pytest.raises(FetchError) as e:
        c.get_bytes("https://x")
    assert e.value.status == 403 and len(op.urls) == 1 and not sleeps


def test_network_errors_exhaust_attempts():
    op = FakeOpener([urllib.error.URLError("down")] * 3)
    c, _ = client(op)
    with pytest.raises(FetchError) as e:
        c.get_bytes("https://x")
    assert e.value.attempts == 3


def test_key_redacted_from_errors_and_log(monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", FAKE_KEY)
    op = FakeOpener([500, 500, 500])
    c, _ = client(op)
    url = build_url("https://api.eia.gov/v2/petroleum/pri/spt/data/", [("api_key", FAKE_KEY), ("data[0]", "value")])
    assert FAKE_KEY in url  # the key is only in the outbound request ...
    with pytest.raises(FetchError) as e:
        c.get_bytes(url)
    assert FAKE_KEY not in str(e.value)  # ... never in errors
    assert all(FAKE_KEY not in str(x) for x in c.log)  # ... or logs
    assert "api_key=***" in str(e.value)


def test_build_url_keeps_eia_brackets():
    u = build_url("https://a/b/", [("data[0]", "value"), ("facets[series][]", "RWTC")])
    assert "data[0]=value" in u and "facets[series][]=RWTC" in u
