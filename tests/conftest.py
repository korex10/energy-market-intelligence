import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from emi.settings import Settings, load_config  # noqa: E402

FAKE_KEY = "TESTKEY1234567890abcdef"


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeOpener:
    """Queue of responses: bytes/dict -> 200 body; int -> HTTPError; Exception -> raised."""

    def __init__(self, responses=None, router=None):
        self.responses = list(responses or [])
        self.router = router
        self.urls = []

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.urls.append(url)
        r = self.router(url) if self.router else self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, tuple):  # (status, headers)
            code, hdrs = r
            raise urllib.error.HTTPError(url, code, "err", hdrs, io.BytesIO(b'{"error":"x"}'))
        if isinstance(r, int):
            raise urllib.error.HTTPError(url, r, "err", {}, io.BytesIO(b'{"error":"x"}'))
        if isinstance(r, (dict, list)):
            r = json.dumps(r).encode()
        return FakeResp(r)


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def st(tmp_path):
    out = tmp_path / "output"
    return Settings(eia_api_key=None, anthropic_api_key=None, llm_model=None, db_path=out / "energy.db",
                    out_dir=out, raw_dir=tmp_path / "raw", sample_dir=ROOT / "data" / "sample",
                    http_timeout_s=1, http_max_attempts=3)


def eia_page(series, rows, total=None, units="$/BBL"):
    return {"response": {"total": str(total if total is not None else len(rows)), "frequency": "daily",
                         "data": [{"period": d, "series": series, "value": str(v), "units": units} for d, v in rows]},
            "apiVersion": "2.1.x"}
