"""Command line.

  python -m emi refresh [--source auto|api|mirror|sample] [--no-llm] [--email]
  python -m emi email [--dry-run]   # email the latest briefing (dry run: write output/latest_email.eml, send nothing)
  python -m emi discover            # check EIA routes/facets for the configured series (needs EIA_API_KEY)
  python -m emi query <name>        # run a saved SQL query from sql/queries/
  python -m emi query --list

Exit codes: 0 OK / OK_WITH_WARNINGS, 1 BLOCKED_BY_DQ, 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

from . import db, notify
from .http import FetchError, HttpClient
from .ingest import EIAClient
from .pipeline import refresh
from .settings import load_config, redact, settings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m emi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh")
    r.add_argument("--source", choices=["auto", "api", "mirror", "sample"], default="auto")
    r.add_argument("--no-llm", action="store_true")
    r.add_argument("--email", action="store_true", help="email the briefing (or a data alert) after the refresh")
    em = sub.add_parser("email")
    em.add_argument("--dry-run", action="store_true")
    sub.add_parser("discover")
    q = sub.add_parser("query")
    q.add_argument("name", nargs="?")
    q.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    st = settings()

    try:
        if a.cmd == "refresh":
            res = refresh(a.source, st=st, use_llm=not a.no_llm)
            print(f"status: {res['status']}  run: {res['run_id']}")
            for sid, s in res["sources"].items():
                tried = ", ".join(f"{t['source']}=" + ("ok" if t["ok"] else "skipped (no key)" if str(t.get("error", "")).startswith("skipped")
                                                  else "failed") for t in s["attempts"])
                print(f"  {sid:<10} source={s['source']:<7} rows={s['rows']:<6} ({tried})")
            print(f"  rows inserted={res['counts']['inserted']} updated={res['counts']['updated']} unchanged={res['counts']['unchanged']}")
            c = res["checks"]
            print(f"  checks pass={sum(x['status']=='PASS' for x in c)} warn={sum(x['status']=='WARN' for x in c)} fail={sum(x['status']=='FAIL' for x in c)}")
            for x in c:
                if x["status"] != "PASS":
                    print(f"    {x['status']}: {x['series']}: {x['check']} - {x['detail']}")
            print(f"  report: {res['report']}")
            print(f"  database: {st.db_path}")
            if a.email:
                ec = notify.email_settings()
                msg = (notify.blocked_message(ec["from"], ec["to"], res) if res["status"] == "BLOCKED_BY_DQ"
                       else notify.build_message(st.out_dir, ec["from"] or "", ec["to"]))
                notify.send(msg, ec)
                print(f"  emailed to {len(ec['to'])} recipient(s)")
            return 1 if res["status"] == "BLOCKED_BY_DQ" else 0
        if a.cmd == "email":
            ec = notify.email_settings()
            msg = notify.build_message(st.out_dir, ec["from"] or "you@example.com", ec["to"] or ["you@example.com"])
            if a.dry_run:
                path = st.out_dir / "latest_email.eml"
                path.write_bytes(bytes(msg))
                print(f"dry run: nothing sent. Email written to {path}")
                print(f"  subject: {msg['Subject']}")
                return 0
            notify.send(msg, ec)
            print(f"emailed to {len(ec['to'])} recipient(s)")
            return 0
        if a.cmd == "discover":
            if not st.eia_api_key:
                print("EIA_API_KEY is not set. Copy .env.example to .env and add your key.")
                return 2
            client = EIAClient(st.eia_api_key, HttpClient(st.http_timeout_s, st.http_max_attempts))
            for s in load_config()["series"]:
                meta = client.metadata(s["eia"]["route"]).get("response", {})
                facets = [f.get("id") for f in meta.get("facets", [])]
                freqs = [f.get("id") for f in meta.get("frequency", [])]
                cols = list((meta.get("data") or {}).keys())
                ok = s["eia"]["facet"] in facets and s["eia"]["frequency"] in freqs and "value" in cols
                print(f"{s['id']:<10} route={s['eia']['route']:<22} facets={facets} frequencies={freqs} data={cols} -> {'OK' if ok else 'CHECK CONFIG'}")
            return 0
        if a.cmd == "query":
            if a.list or not a.name:
                print("\n".join(db.list_queries()))
                return 0
            conn = db.connect(st.db_path)
            with pd.option_context("display.width", 200, "display.max_rows", 200, "display.max_columns", 20):
                print(db.query(conn, a.name).to_string(index=False))
            return 0
    except notify.EmailNotConfigured as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except FetchError as e:
        print(f"ERROR: {redact(e)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
