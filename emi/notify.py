"""Email delivery of the latest briefing (optional; off unless configured).

Settings come from the environment or the git-ignored .env, like the API key:
  EMI_SMTP_HOST, EMI_SMTP_PORT (default 587, STARTTLS), EMI_SMTP_USER, EMI_SMTP_PASSWORD,
  EMI_EMAIL_FROM (default = EMI_SMTP_USER), EMI_EMAIL_TO (comma-separated)

`build_message` is pure (no network) so it can be tested and previewed with --dry-run,
which writes the email to output/latest_email.eml instead of sending it.
The password is never written to the message, logs or files (it is in settings.SECRET_ENV_VARS).
"""
from __future__ import annotations

import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from .insights import nice_date
from .settings import redact


class EmailNotConfigured(RuntimeError):
    pass


def email_settings() -> dict:
    s = {"host": os.environ.get("EMI_SMTP_HOST"), "port": int(os.environ.get("EMI_SMTP_PORT", 587)),
         "user": os.environ.get("EMI_SMTP_USER"), "password": os.environ.get("EMI_SMTP_PASSWORD"),
         "to": [a.strip() for a in os.environ.get("EMI_EMAIL_TO", "").split(",") if a.strip()]}
    s["from"] = os.environ.get("EMI_EMAIL_FROM") or s["user"]
    return s


def build_message(out_dir: Path, sender: str, to: list[str]) -> EmailMessage:
    """Email from the latest run: findings in the body, the HTML report attached (or a data alert if blocked)."""
    latest = json.loads((out_dir / "latest_metrics.json").read_text(encoding="utf-8"))
    run, ins = latest["run"], latest["insights"]
    last = max(m["last_date"] for m in latest["metrics"].values())
    msg = EmailMessage()
    msg["From"], msg["To"] = sender, ", ".join(to)
    msg["Subject"] = f"Energy price briefing: prices through {nice_date(last)}"
    lines = [f"Energy Market Intelligence: price briefing (data through {nice_date(last)}).", "",
             "Key findings:"] + [f"- {t}" for t in ins["items"]] + [
             "", "The full report is attached: open it in any web browser.",
             f"Run {run['run_id']}, status {run['status']}. Source: U.S. Energy Information Administration (EIA).",
             "Not investment advice."]
    msg.set_content("\n".join(lines))
    report = out_dir / f"energy_market_report_{last}.html"
    if report.exists():
        msg.add_attachment(report.read_bytes(), maintype="text", subtype="html", filename=report.name)
    return msg


def blocked_message(sender: str, to: list[str], result: dict) -> EmailMessage:
    """Short alert when a data check failed: no report is published, so the reader knows why nothing arrived."""
    msg = EmailMessage()
    msg["From"], msg["To"] = sender, ", ".join(to)
    msg["Subject"] = "Energy price briefing: held back by a data check"
    fails = [f"- {c['series']}: {c['check']} ({c['detail']})" for c in result["checks"] if c["status"] == "FAIL"]
    msg.set_content("Today's briefing was not published because the data failed a check:\n" + "\n".join(fails) +
                    f"\n\nRun {result['run_id']}. The affected data was quarantined; no figures were sent.")
    return msg


def send(msg: EmailMessage, cfg: dict, smtp_factory=smtplib.SMTP) -> None:
    if not (cfg["host"] and cfg["user"] and cfg["password"] and cfg["to"]):
        raise EmailNotConfigured("email is not set up: add EMI_SMTP_HOST, EMI_SMTP_USER, EMI_SMTP_PASSWORD and "
                                 "EMI_EMAIL_TO to .env (see .env.example)")
    try:
        with smtp_factory(cfg["host"], cfg["port"], timeout=30) as s:
            s.starttls()
            s.login(cfg["user"], cfg["password"])
            s.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(redact(f"email failed: {type(e).__name__}: {e}")) from None
