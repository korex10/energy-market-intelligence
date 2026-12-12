"""Secrets must never land in git-tracked files, logs, the database or outputs."""
import datetime as dt
import re
import sqlite3
from pathlib import Path

from emi.http import HttpClient
from emi.pipeline import refresh
from conftest import FAKE_KEY, FakeOpener, eia_page

ROOT = Path(__file__).resolve().parent.parent


def test_gitignore_covers_secrets_and_generated_files():
    gi = (ROOT / ".gitignore").read_text()
    for pat in (".env", "output/", "data/raw/", "*.db"):
        assert pat in gi
    assert "!.env.example" in gi


def test_env_example_has_no_values():
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            assert line.split("=", 1)[1].strip() == "", line


def test_no_key_like_strings_in_repo():
    pat = re.compile(r"(api_key=|x-api-key|sk-ant-)[A-Za-z0-9_\-]{12,}")
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".md", ".json", ".sql", ".dax", ".m", ".txt", ".csv", ".example"} \
                and "output" not in p.parts and ".pytest_cache" not in p.parts:
            text = p.read_text(encoding="utf-8", errors="ignore")
            assert not [h for h in pat.finditer(text) if FAKE_KEY not in h.group(0)], p


def test_api_key_absent_from_all_artifacts(st, cfg, monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", FAKE_KEY)
    st = st.__class__(**{**st.__dict__, "eia_api_key": FAKE_KEY})
    sample = {s["id"]: (ROOT / "data" / "sample" / f"{s['id']}.csv").read_text().splitlines()[1:] for s in cfg["series"]}

    def router(url):
        sid = next(s for s in cfg["series"] if f"[]={s['eia']['series']}" in url)
        rows = [tuple(l.split(",")) for l in sample[sid["id"]]]
        return eia_page(sid["eia"]["series"], rows, units=sid["eia"]["units"])

    op = FakeOpener(router=router)
    r = refresh("api", cfg=cfg, st=st, run_date=dt.date(2026, 11, 27),
                http=HttpClient(1, 1, opener=op, sleep=lambda s: None), use_llm=False)
    assert r["status"] in ("OK", "OK_WITH_WARNINGS")
    assert all(v["source"] == "api" for v in r["sources"].values())
    assert any(FAKE_KEY in u for u in op.urls)  # it was really used
    for p in list(st.out_dir.rglob("*")) + list(st.raw_dir.rglob("*")):
        if p.is_file():
            assert FAKE_KEY.encode() not in p.read_bytes(), p
    conn = sqlite3.connect(st.db_path)
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for row in conn.execute(f"SELECT * FROM {t}"):
            assert FAKE_KEY not in " ".join(map(str, row)), t
