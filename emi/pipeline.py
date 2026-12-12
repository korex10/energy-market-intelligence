"""Orchestrator: one refresh = extract -> validate -> load -> metrics -> insights -> outputs.

Run status:
  OK                 all checks passed
  OK_WITH_WARNINGS   no failures, at least one warning (e.g. sample data, historical negative price)
  BLOCKED_BY_DQ      a series failed a check: it was quarantined; no report/insights are published
  ERROR              an exception (message redacted and stored in etl_run.error)
"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

from . import db, ingest, insights, metrics, report, validate
from .http import HttpClient
from .settings import Settings, load_config, redact, settings as get_settings


def refresh(mode: str = "auto", *, cfg: dict | None = None, st: Settings | None = None,
            run_date: dt.date | None = None, http: HttpClient | None = None, llm=None, use_llm: bool = True) -> dict:
    t0 = time.time()
    cfg = cfg or load_config()
    st = st or get_settings()
    run_date = run_date or dt.date.today()
    now = dt.datetime.now()
    run_id = now.strftime("%Y%m%dT%H%M%S%f")[:-3]
    http = http or HttpClient(st.http_timeout_s, st.http_max_attempts)
    st.out_dir.mkdir(parents=True, exist_ok=True)

    conn = db.connect(st.db_path)
    db.init_schema(conn)
    db.upsert_series(conn, cfg)
    db.start_run(conn, run_id, str(run_date), now.isoformat(timespec="seconds"), mode)
    conn.commit()

    frames, checks, mets, sources = {}, [], {}, {}
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    status, error, report_path = "ERROR", None, None
    try:
        for s in cfg["series"]:
            ex = ingest.extract(s, mode, http=http, api_key=st.eia_api_key, raw_dir=st.raw_dir,
                                sample_dir=st.sample_dir, stamp=run_id, start=cfg.get("history_start"))
            clean, ch = validate.validate(ex, s, run_date)
            checks += ch
            ok = not any(c["status"] == "FAIL" for c in ch)
            sources[s["id"]] = {"source": ex.source, "raw_file": ex.raw_file, "sha256": ex.sha256,
                                "rows": ex.rows, "attempts": ex.attempts}
            db.record_extract(conn, run_id, ex, ok)
            if ok:
                c = db.load_prices(conn, run_id, s["id"], ex.source, clean, cfg.get("history_start"))
                counts = {k: counts[k] + c[k] for k in counts}
                frames[s["id"]] = clean
                mets[s["id"]] = metrics.compute_metrics(clean, cfg["z_threshold"])
        checks += validate.cross_checks(frames, tuple(cfg.get("spread_band_usd", (-5, 25))))
        db.record_checks(conn, run_id, checks)
        n_fail = sum(c["status"] == "FAIL" for c in checks)
        n_warn = sum(c["status"] == "WARN" for c in checks)
        status = "BLOCKED_BY_DQ" if n_fail else "OK_WITH_WARNINGS" if n_warn else "OK"
        conn.commit()

        pbi_counts = db.export_powerbi(conn, st.out_dir / "powerbi")
        snapshot = db.query(conn, "latest_snapshot")
        (st.out_dir / "validation_report.json").write_text(json.dumps(checks, indent=2))
        if status != "BLOCKED_BY_DQ":
            facts = insights.build_facts(cfg, mets, metrics.spread_stats(frames), checks,
                                         {k: v["source"] for k, v in sources.items()})
            if llm is None and use_llm and st.anthropic_api_key and st.llm_model:
                llm = insights.anthropic_llm(st.anthropic_api_key, st.llm_model, http)
            ins = insights.generate(facts, llm if use_llm else None)
            info = {"run_id": run_id, "run_date": str(run_date), "run_ts": now.strftime("%Y-%m-%d %H:%M"),
                    "status": status, "sources": sources}
            last = max(m["last_date"] for m in mets.values())
            report_path = st.out_dir / f"energy_market_report_{last}.html"
            report_path.write_text(report.render(cfg, frames, mets, checks, ins, info), encoding="utf-8")
            (st.out_dir / "latest_metrics.json").write_text(json.dumps(
                {"run": info, "metrics": mets, "facts": facts, "insights": ins,
                 "sql_snapshot": json.loads(snapshot.to_json(orient="records"))}, indent=2, default=str))
        result = {"status": status, "run_id": run_id, "report": str(report_path) if report_path else None,
                  "counts": counts, "checks": checks, "sources": sources, "metrics": mets,
                  "powerbi": pbi_counts, "snapshot": snapshot}
        return result
    except Exception as e:
        error = redact(f"{type(e).__name__}: {e}")
        status = "ERROR"
        raise
    finally:
        db.finish_run(conn, run_id, finished_at=dt.datetime.now().isoformat(timespec="seconds"), status=status,
                      rows_inserted=counts["inserted"], rows_updated=counts["updated"],
                      rows_unchanged=counts["unchanged"],
                      checks_pass=sum(c["status"] == "PASS" for c in checks),
                      checks_warn=sum(c["status"] == "WARN" for c in checks),
                      checks_fail=sum(c["status"] == "FAIL" for c in checks),
                      duration_s=round(time.time() - t0, 3), error=error)
        conn.commit()
        try:
            db.export_run_history(conn, st.out_dir / "powerbi")
        finally:
            conn.close()
