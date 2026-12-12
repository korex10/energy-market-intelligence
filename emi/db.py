"""Load layer: SQLite star schema, idempotent upserts, audit trail, SQL queries, Power BI export."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from .ingest import Extract
from .settings import ROOT, redact

SQL_DIR = ROOT / "sql"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))


def upsert_series(conn: sqlite3.Connection, cfg: dict) -> None:
    conn.executemany(
        """INSERT INTO dim_series(series_id, name, unit, eia_route, eia_series) VALUES (?,?,?,?,?)
           ON CONFLICT(series_id) DO UPDATE SET name=excluded.name, unit=excluded.unit,
           eia_route=excluded.eia_route, eia_series=excluded.eia_series""",
        [(s["id"], s["name"], s["unit"], s["eia"]["route"], s["eia"]["series"]) for s in cfg["series"]])


def ensure_dates(conn: sqlite3.Connection, start: pd.Timestamp, end: pd.Timestamp) -> None:
    dr = pd.date_range(start.normalize(), end.normalize(), freq="D")
    iso = dr.isocalendar()
    rows = [(d.strftime("%Y-%m-%d"), d.year, d.quarter, d.month, d.strftime("%b"), d.strftime("%Y-%m"),
             int(w), int(d.weekday() < 5)) for d, w in zip(dr, iso.week.values)]
    conn.executemany("INSERT OR IGNORE INTO dim_date VALUES (?,?,?,?,?,?,?,?)", rows)


def start_run(conn, run_id: str, run_date: str, started_at: str, mode: str) -> None:
    conn.execute("INSERT INTO etl_run(run_id, run_date, started_at, mode) VALUES (?,?,?,?)",
                 (run_id, run_date, started_at, mode))


def finish_run(conn, run_id: str, **kw) -> None:
    if "error" in kw and kw["error"]:
        kw["error"] = redact(kw["error"])
    cols = ", ".join(f"{k} = ?" for k in kw)
    conn.execute(f"UPDATE etl_run SET {cols} WHERE run_id = ?", (*kw.values(), run_id))


def record_extract(conn, run_id: str, ex: Extract, loaded: bool) -> None:
    conn.execute("INSERT INTO source_extract VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (run_id, ex.series_id, ex.source, ex.raw_file, ex.bytes, ex.sha256, ex.rows, ex.units,
                  int(loaded), redact(json.dumps(ex.attempts))))


def record_checks(conn, run_id: str, checks: list[dict]) -> None:
    conn.executemany("INSERT INTO dq_check VALUES (?,?,?,?,?)",
                     [(run_id, c["series"], c["check"], c["status"], redact(c["detail"])) for c in checks])


def load_prices(conn, run_id: str, series_id: str, source: str, clean: pd.DataFrame,
                history_start: str | None = None) -> dict:
    """Idempotent upsert. Returns counts of inserted / updated (revised) / unchanged rows."""
    df = clean if not history_start else clean[clean["date"] >= pd.Timestamp(history_start)]
    if df.empty:
        return {"inserted": 0, "updated": 0, "unchanged": 0}
    ensure_dates(conn, df["date"].min(), df["date"].max())
    existing = dict(conn.execute("SELECT date_key, value FROM fact_price WHERE series_id = ?", (series_id,)).fetchall())
    ins, upd, same, revs = [], [], 0, []
    for d, v in zip(df["date"].dt.strftime("%Y-%m-%d"), df["value"].astype(float)):
        old = existing.get(d)
        if old is None:
            ins.append((series_id, d, v, source, run_id))
        elif abs(old - v) > 1e-9:
            upd.append((v, source, run_id, series_id, d))
            revs.append((series_id, d, old, v, run_id))
        else:
            same += 1
    conn.executemany("INSERT INTO fact_price VALUES (?,?,?,?,?)", ins)
    conn.executemany("UPDATE fact_price SET value=?, source=?, loaded_run=? WHERE series_id=? AND date_key=?", upd)
    conn.executemany("INSERT OR REPLACE INTO fact_price_revision VALUES (?,?,?,?,?)", revs)
    return {"inserted": len(ins), "updated": len(upd), "unchanged": same}


def query(conn, name: str) -> pd.DataFrame:
    sql = (SQL_DIR / "queries" / f"{name}.sql").read_text(encoding="utf-8")
    return pd.read_sql_query(sql, conn)


def list_queries() -> list[str]:
    return sorted(p.stem for p in (SQL_DIR / "queries").glob("*.sql"))


def export_powerbi(conn, out_dir: Path) -> dict:
    """Power BI reads these CSVs (no ODBC driver needed). They are SELECTs from the database,
    so the dashboard and the SQL layer share one source of truth."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "fact_price.csv": "SELECT date_key AS date, series_id, value, source FROM fact_price ORDER BY series_id, date_key",
        "dim_series.csv": "SELECT series_id, name, unit, eia_route, eia_series FROM dim_series ORDER BY series_id",
        "dim_date.csv": """SELECT date_key AS date, year, quarter, month, month_name, year_month, iso_week, is_weekday
                           FROM dim_date WHERE date_key BETWEEN (SELECT MIN(date_key) FROM fact_price)
                           AND (SELECT MAX(date_key) FROM fact_price) ORDER BY date_key""",
        "dq_check_latest.csv": """SELECT series_id, check_name, status, detail FROM dq_check
                                  WHERE run_id = (SELECT run_id FROM etl_run ORDER BY started_at DESC LIMIT 1)""",
    }
    counts = {}
    for name, sql in files.items():
        df = pd.read_sql_query(sql, conn)
        df.to_csv(out_dir / name, index=False)
        counts[name] = len(df)
    snap = query(conn, "latest_snapshot")
    snap.round(4).to_csv(out_dir / "reconciliation_targets.csv", index=False)
    counts["reconciliation_targets.csv"] = len(snap)
    return counts


def export_run_history(conn, out_dir: Path) -> int:
    """Written after the run is finalised, so the current run carries its final status."""
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_sql_query("SELECT * FROM etl_run WHERE finished_at IS NOT NULL ORDER BY started_at", conn)
    df.to_csv(out_dir / "run_history.csv", index=False)
    return len(df)
