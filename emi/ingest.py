"""Extract layer: EIA API v2 (primary) -> public mirror -> bundled sample (fallback).

Every extract keeps an immutable raw copy in data/raw/ with its sha256 so a run can be
audited and replayed. The API key is sent only in the request URL (EIA v2 does not
read it from headers) and is redacted from every stored or logged string.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .http import FetchError, HttpClient, build_url
from .settings import redact

EIA_BASE = "https://api.eia.gov/v2"
PAGE = 5000  # EIA v2 JSON maximum rows per response
SOURCES = ("api", "mirror", "sample")


@dataclass
class Extract:
    series_id: str
    source: str  # api | mirror | sample
    frame: pd.DataFrame  # columns: date, value (raw, unvalidated)
    raw_file: str
    bytes: int
    sha256: str
    rows: int
    units: str | None = None
    reference_date: str | None = None  # freshness reference for sample data
    attempts: list[dict] = field(default_factory=list)


class EIAClient:
    def __init__(self, api_key: str, http: HttpClient):
        if not api_key:
            raise ValueError("EIA_API_KEY is not set")
        self.api_key = api_key
        self.http = http

    def _url(self, route: str, extra: list[tuple[str, str]]) -> str:
        return build_url(f"{EIA_BASE}/{route.strip('/')}/data/", [("api_key", self.api_key), *extra])

    def series(self, eia: dict, start: str | None = None) -> tuple[list[dict], list[dict]]:
        """Return (rows, pages). Pages through results until response.total is reached."""
        params = [("frequency", eia.get("frequency", "daily")), ("data[0]", "value"),
                  (f"facets[{eia.get('facet', 'series')}][]", eia["series"]),
                  ("sort[0][column]", "period"), ("sort[0][direction]", "asc"), ("length", str(PAGE))]
        if start:
            params.append(("start", start))
        rows, pages, offset, total = [], [], 0, None
        while True:
            payload = self.http.get_json(self._url(eia["route"], params + [("offset", str(offset))]))
            if "error" in payload:
                raise FetchError(f"EIA API error {payload.get('code', '')}: {payload['error']}")
            resp = payload.get("response") or {}
            data = resp.get("data") or []
            total = int(resp.get("total") or 0)
            pages.append({"offset": offset, "rows": len(data), "total": total,
                          "warnings": [w.get("description") for w in payload.get("warnings", []) if isinstance(w, dict)]})
            rows.extend(data)
            offset += len(data)
            if not data or offset >= total or len(pages) > 50:
                break
        if total and len(rows) != total:
            raise FetchError(f"EIA pagination incomplete: got {len(rows)} of {total} rows")
        return rows, pages

    def metadata(self, route: str) -> dict:
        url = build_url(f"{EIA_BASE}/{route.strip('/')}/", [("api_key", self.api_key)])
        return self.http.get_json(url)


def eia_rows_to_frame(rows: list[dict], expected_series: str) -> tuple[pd.DataFrame, str | None]:
    """EIA returns values as strings; keep them raw here, validation coerces and counts."""
    wrong = {r.get("series") for r in rows if r.get("series") not in (None, expected_series)}
    if wrong:
        raise FetchError(f"EIA returned unexpected series {sorted(wrong)} (expected {expected_series})")
    units = {r.get("units") for r in rows if r.get("units")}
    df = pd.DataFrame({"date": [r.get("period") for r in rows], "value": [r.get("value") for r in rows]})
    return df, (units.pop() if len(units) == 1 else ("MIXED:" + ",".join(sorted(units)) if units else None))


def _save_raw(raw_dir: Path, name: str, data: bytes) -> tuple[str, int, str]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / name).write_bytes(data)
    return name, len(data), hashlib.sha256(data).hexdigest()


def from_api(s: dict, client: EIAClient, raw_dir: Path, stamp: str, start: str | None) -> Extract:
    rows, pages = client.series(s["eia"], start)
    df, units = eia_rows_to_frame(rows, s["eia"]["series"])
    body = json.dumps({"series": s["eia"]["series"], "route": s["eia"]["route"], "pages": pages, "data": rows}).encode()
    name, n, sha = _save_raw(raw_dir, f"{s['id']}_api_{stamp}.json", body)
    return Extract(s["id"], "api", df, name, n, sha, len(df), units)


def parse_csv_bytes(b: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(b), dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]
    return df.rename(columns={df.columns[0]: "date", df.columns[1]: "value"})[["date", "value"]]


def from_mirror(s: dict, http: HttpClient, raw_dir: Path, stamp: str) -> Extract:
    b = http.get_bytes(s["mirror_url"])
    name, n, sha = _save_raw(raw_dir, f"{s['id']}_mirror_{stamp}.csv", b)
    df = parse_csv_bytes(b)
    return Extract(s["id"], "mirror", df, name, n, sha, len(df), None)


def from_sample(s: dict, sample_dir: Path) -> Extract:
    manifest = json.loads((sample_dir / "MANIFEST.json").read_text())
    meta = manifest["series"][s["id"]]
    b = (sample_dir / meta["file"]).read_bytes()
    sha = hashlib.sha256(b).hexdigest()
    if sha != meta["sha256"]:
        raise FetchError(f"sample file {meta['file']} checksum mismatch (expected {meta['sha256'][:12]}, got {sha[:12]})")
    df = parse_csv_bytes(b)
    return Extract(s["id"], "sample", df, "sample/" + meta["file"], len(b), sha, len(df), None,
                   reference_date=manifest["as_of"])


def extract(s: dict, mode: str, *, http: HttpClient, api_key: str | None, raw_dir: Path,
            sample_dir: Path, stamp: str, start: str | None = None) -> Extract:
    """mode: auto (api -> mirror -> sample) or one of api | mirror | sample (no fallback)."""
    order = {"auto": ["api", "mirror", "sample"], "api": ["api"], "mirror": ["mirror"], "sample": ["sample"]}[mode]
    attempts: list[dict] = []
    for src in order:
        try:
            if src == "api":
                if not api_key:
                    attempts.append({"source": "api", "ok": False, "error": "skipped: EIA_API_KEY not set"})
                    if mode == "api":
                        raise FetchError("EIA_API_KEY not set (copy .env.example to .env and add your key)")
                    continue
                ex = from_api(s, EIAClient(api_key, http), raw_dir, stamp, start)
            elif src == "mirror":
                ex = from_mirror(s, http, raw_dir, stamp)
            else:
                ex = from_sample(s, sample_dir)
            attempts.append({"source": src, "ok": True, "rows": ex.rows})
            ex.attempts = attempts
            return ex
        except (FetchError, ValueError, KeyError, OSError, pd.errors.ParserError) as e:
            attempts.append({"source": src, "ok": False, "error": redact(e)})
            if mode != "auto":
                raise FetchError(f"{s['id']}: {src} extract failed: {e}") from None
    raise FetchError(f"{s['id']}: all sources failed: {json.dumps(attempts)}")


def nan_to_none(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x
