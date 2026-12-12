import datetime as dt
import json

from emi import insights
from emi.http import HttpClient
from emi.pipeline import refresh
from conftest import FakeOpener


def facts(st, cfg):
    r = refresh("sample", cfg=cfg, st=st, run_date=dt.date(2026, 11, 27),
                http=HttpClient(1, 1, opener=FakeOpener(), sleep=lambda s: None), use_llm=False)
    return json.load(open(st.out_dir / "latest_metrics.json"))["facts"]


def test_every_rule_insight_is_grounded(st, cfg):
    f = facts(st, cfg)
    items = insights.rule_insights(f)
    assert len(items) >= 5
    for it in items:
        ok, problems = insights.verify_grounding(it["text"], f)
        assert ok, (it["text"], problems)


def test_grounding_rejects_invented_number(st, cfg):
    f = facts(st, cfg)
    ok, problems = insights.verify_grounding("WTI was $82.24 and will reach $95.13 next month.", f)
    assert not ok and any("95.13" in p for p in problems) and any("will" in p for p in problems)


def test_grounding_rejects_causal_claim(st, cfg):
    f = facts(st, cfg)
    ok, problems = insights.verify_grounding("WTI fell 8.1% on the week due to OPEC.", f)
    assert not ok and any("due to" in p for p in problems)


def test_llm_output_accepted_only_when_grounded(st, cfg):
    f = facts(st, cfg)
    good = lambda p: json.dumps(["WTI closed at $82.24 on 2026-11-24, down 8.1% on the week.",
                                 "Henry Hub is 20.5% lower than a year ago."])
    r = insights.generate(f, good)
    assert r["method"] == "llm+verified" and len(r["items"]) == 2
    bad = lambda p: json.dumps(["Brent rose 12.7% this week."])
    r = insights.generate(f, bad)
    assert r["method"] == "rules" and "rejected" in r["llm_status"]


def test_llm_failure_falls_back(st, cfg):
    f = facts(st, cfg)
    def boom(p):
        raise ValueError("timeout")
    r = insights.generate(f, boom)
    assert r["method"] == "rules" and "failed" in r["llm_status"]
    r = insights.generate(f, lambda p: "not json")
    assert r["method"] == "rules"


def test_prompt_contains_only_aggregates(st, cfg):
    f = facts(st, cfg)
    seen = {}
    insights.generate(f, lambda p: seen.setdefault("p", p) and "[]")
    assert "FACTS" in seen["p"] and len(seen["p"]) < 8000  # summary only, no raw series
