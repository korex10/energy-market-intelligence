"""Email delivery: message content, alert on blocked runs, no secret leakage, and no sending unless configured."""
import datetime as dt
import email

import pytest

from emi import notify
from emi.http import HttpClient
from emi.pipeline import refresh
from conftest import FakeOpener

PASSWORD = "app-password-123456"


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        pass

    def login(self, user, pw):
        assert pw == PASSWORD

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def run(st, cfg):
    return refresh("sample", cfg=cfg, st=st, run_date=dt.date(2026, 11, 27),
                   http=HttpClient(1, 1, opener=FakeOpener(), sleep=lambda s: None), use_llm=False)


def test_email_has_findings_and_report_and_no_password(st, cfg, monkeypatch):
    monkeypatch.setenv("EMI_SMTP_PASSWORD", PASSWORD)
    run(st, cfg)
    msg = notify.build_message(st.out_dir, "me@example.com", ["boss@example.com"])
    raw = bytes(msg).decode("utf-8", "ignore")
    assert msg["Subject"].startswith("Energy price briefing: prices through")
    assert "Key findings:" in msg.get_body(("plain",)).get_content()
    assert [p.get_filename() for p in msg.iter_attachments()][0].startswith("energy_market_report_")
    assert PASSWORD not in raw
    cfg_mail = {"host": "smtp.example.com", "port": 587, "user": "me@example.com", "password": PASSWORD,
                "from": "me@example.com", "to": ["boss@example.com"]}
    FakeSMTP.sent.clear()
    notify.send(msg, cfg_mail, smtp_factory=FakeSMTP)
    assert len(FakeSMTP.sent) == 1


def test_email_refuses_to_send_when_not_configured(st, cfg):
    run(st, cfg)
    msg = notify.build_message(st.out_dir, "me@example.com", [])
    with pytest.raises(notify.EmailNotConfigured):
        notify.send(msg, {"host": None, "port": 587, "user": None, "password": None, "from": None, "to": []},
                    smtp_factory=FakeSMTP)


def test_blocked_run_sends_alert_without_figures():
    res = {"run_id": "R1", "checks": [{"series": "wti", "check": "no duplicate dates", "status": "FAIL", "detail": "3 duplicates"},
                                      {"series": "brent", "check": "x", "status": "PASS", "detail": ""}]}
    m = notify.blocked_message("me@example.com", ["boss@example.com"], res)
    body = m.get_content()
    assert "held back" in m["Subject"] and "no duplicate dates" in body and "brent" not in body
