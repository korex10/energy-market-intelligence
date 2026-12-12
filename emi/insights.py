"""Automated insights grounded in the computed data.

Two generators share one fact sheet (`build_facts`):
  * rules (default): deterministic sentences; every number comes from the fact sheet.
  * llm (optional, needs ANTHROPIC_API_KEY + EMI_LLM_MODEL): a language model rewrites
    the facts as prose. Its output is accepted ONLY if `verify_grounding` finds that every
    number it states appears in the fact sheet, and that it makes no causal claims,
    forecasts or advice. Otherwise the run falls back to the rule-based insights and
    records why. Only the aggregated fact sheet is sent, never raw data or keys.
"""
from __future__ import annotations

import json
import re
from typing import Callable

from .http import FetchError, HttpClient

LIMITATIONS = [
    "Descriptive only: the data shows what prices did, not why. No causes, forecasts or trading advice are given.",
    "EIA spot prices are daily assessments; futures prices quoted in the news differ in level and timing.",
    "Unusual-move flags are statistical (z-score of daily log return vs the prior ~250 trading days); "
    "a flag is a prompt to investigate, not a verdict.",
    "Week-over-week, month-over-month and year-over-year changes compare the latest close with the last trading day "
    "on or before 7, 30 and 365 calendar days earlier.",
    "Past-year highest and lowest prices are daily closing prices over the 365 days to the latest date.",
]

FORBIDDEN = [r"\bdue to\b", r"\bbecause\b", r"\bdriven by\b", r"\bcaused?\b", r"\bas a result of\b", r"\bowing to\b",
             r"\bwill\b", r"\bforecast", r"\bexpect", r"\blikely to\b", r"\bshould (buy|sell)\b", r"\brecommend"]
WINDOW_NUMBERS = {1, 2, 7, 20, 21, 30, 52, 90, 250, 252, 365}


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def build_facts(cfg: dict, metrics: dict, spread: dict | None, checks: list[dict], sources: dict) -> dict:
    series = []
    for s in cfg["series"]:
        m = metrics.get(s["id"])
        if not m:
            continue
        top = max(m["anomalies_21d"], key=lambda a: abs(a["z"])) if m["anomalies_21d"] else None
        series.append({
            "id": s["id"], "name": s["name"], "unit": s["unit"], "first_date": m.get("first_date"),
            "last_date": m["last_date"], "last": _r(m["last"]),
            "chg_1w_pct": _r(m["chg_1w_pct"], 1), "chg_1m_pct": _r(m["chg_1m_pct"], 1), "chg_1y_pct": _r(m["chg_1y_pct"], 1),
            "prev_1w": _r(m.get("prev_1w")), "prev_1w_date": m.get("prev_1w_date"),
            "prev_1m": _r(m.get("prev_1m")), "prev_1m_date": m.get("prev_1m_date"),
            "prev_1y": _r(m.get("prev_1y")), "prev_1y_date": m.get("prev_1y_date"),
            "chg_1m_pctile": _r(m.get("chg_1m_pctile"), 0),
            "high_52w": _r(m["high_52w"]), "high_52w_date": m["high_52w_date"],
            "low_52w": _r(m["low_52w"]), "low_52w_date": m["low_52w_date"],
            "pos_in_52w_range_pct": _r(m["pos_in_52w_range_pct"], 0),
            "vol20_ann_pct": _r(m["vol20_ann_pct"], 0), "vol_1y_ann_pct": _r(m["vol_1y_ann_pct"], 0),
            "unusual_moves_21d": len(m["anomalies_21d"]),
            "largest_unusual_move": None if not top else {"date": top["date"], "pct": _r(top["return_pct"], 1), "z": _r(top["z"], 1)},
            "source": sources.get(s["id"]),
        })
    return {
        "series": series,
        "brent_wti_spread": None if not spread else {k: (_r(v) if isinstance(v, float) else v) for k, v in spread.items()},
        "data_quality": {k: sum(c["status"] == k for c in checks) for k in ("PASS", "WARN", "FAIL")},
        "z_threshold": cfg["z_threshold"],
    }


def _usd(x, d=2):
    return f"-${abs(x):.{d}f}" if x < 0 else f"${x:.{d}f}"


def _signed(x, d=1):
    return "n/a" if x is None else f"{x:+.{d}f}%"


def nice_date(iso: str | None) -> str:
    """2026-11-24 -> 24 Nov 2026 (every number still appears in the ISO date, so grounding holds)."""
    if not iso:
        return "n/a"
    import datetime as _dt
    d = _dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def _per(unit: str) -> str:
    return {"bbl": "barrel"}.get(unit.split("/")[-1], unit.split("/")[-1])


def rule_insights(facts: dict) -> list[dict]:
    out = []
    by = {s["id"]: s for s in facts["series"]}
    for s in facts["series"]:
        per = _per(s["unit"])
        t = f"{s['name']} closed at {_usd(s['last'])} per {per} on {nice_date(s['last_date'])}."
        parts = []
        for k, label in (("1w", "week over week"), ("1m", "month over month"), ("1y", "year over year")):
            if s[f"chg_{k}_pct"] is not None:
                parts.append(f"{_signed(s[f'chg_{k}_pct'])} {label} (from {_usd(s[f'prev_{k}'])} on {nice_date(s[f'prev_{k}_date'])})")
        if parts:
            t += " Change: " + "; ".join(parts) + "."
        pc = s.get("chg_1m_pctile")
        if pc is not None and pc >= 80 and s.get("first_date"):
            t += (f" The month-over-month move is larger than {pc:.0f}% of all 30-day moves since "
                  f"{nice_date(s['first_date'])}, so it is unusually large.")
        out.append({"text": t, "series": s["id"], "kind": "level"})
        pos = s["pos_in_52w_range_pct"]
        if pos is not None:
            where = "close to its highest" if pos >= 85 else "close to its lowest" if pos <= 15 else "between its lowest and highest"
            out.append({"text": f"Over the past year {s['name']} ranged from a lowest close of {_usd(s['low_52w'])} "
                                f"({nice_date(s['low_52w_date'])}) to a highest close of {_usd(s['high_52w'])} "
                                f"({nice_date(s['high_52w_date'])}); today's price is {where} price of the year "
                                f"({pos:.0f}% of the way from lowest to highest).", "series": s["id"], "kind": "range"})
        v20, v1 = s["vol20_ann_pct"], s["vol_1y_ann_pct"]
        if v20 and v1:
            if v20 > 1.25 * v1:
                out.append({"text": f"{s['name']} day-to-day swings have been larger than usual: {v20:.0f}% annualised volatility "
                                    f"over the last 20 trading days vs {v1:.0f}% over the past year.", "series": s["id"], "kind": "volatility"})
            elif v20 < 0.75 * v1:
                out.append({"text": f"{s['name']} day-to-day swings have been smaller than usual: {v20:.0f}% annualised volatility "
                                    f"over the last 20 trading days vs {v1:.0f}% over the past year.", "series": s["id"], "kind": "volatility"})
        a = s["largest_unusual_move"]
        if a:
            out.append({"text": f"{s['name']} had {s['unusual_moves_21d']} unusually large daily move(s) in the last 21 trading days; "
                                f"the largest was {a['pct']:+.1f}% on {nice_date(a['date'])} "
                                f"({abs(a['z']):.1f} standard deviations from a typical day).",
                        "series": s["id"], "kind": "anomaly"})
    if {"wti", "henry_hub"} <= by.keys():
        o, g = by["wti"]["chg_1y_pct"], by["henry_hub"]["chg_1y_pct"]
        if o is not None and g is not None and (o > 0) != (g > 0):
            out.append({"text": f"Oil and gas prices have moved in opposite directions over the year: WTI crude {_signed(o)}, "
                                f"Henry Hub gas {_signed(g)}.", "series": "cross", "kind": "divergence"})
    sp = facts.get("brent_wti_spread")
    if sp:
        rel = "wider than" if sp["last"] > sp["avg_1y"] else "narrower than"
        out.append({"text": f"Brent was {_usd(sp['last'])} per barrel above WTI on {nice_date(sp['last_date'])}, {rel} the "
                            f"past-year average gap of {_usd(sp['avg_1y'])} (range {_usd(sp['min_1y'])} to {_usd(sp['max_1y'])}).",
                    "series": "cross", "kind": "spread"})
    dq = facts["data_quality"]
    srcs = sorted({s["source"] for s in facts["series"] if s.get("source")})
    total = dq["PASS"] + dq["WARN"] + dq["FAIL"]
    out.append({"text": f"Data checks: {dq['PASS']} of {total} passed, {dq['WARN']} warning(s), {dq['FAIL']} failure(s); "
                        f"source used: {', '.join(srcs) or 'n/a'}.", "series": "meta", "kind": "quality"})
    return out


# ----------------------------------------------------------------------------- grounding
_NUM = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?")


def _fact_numbers(obj, acc: set[float]) -> set[float]:
    if isinstance(obj, dict):
        for v in obj.values():
            _fact_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _fact_numbers(v, acc)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        acc.add(abs(float(obj)))
    elif isinstance(obj, str):
        for n in _NUM.findall(obj):  # dates such as 2026-11-24 -> 2026, 11, 24
            acc.add(abs(float(n.replace(",", ""))))
    return acc


def verify_grounding(text: str, facts: dict) -> tuple[bool, list[str]]:
    problems = []
    allowed = _fact_numbers(facts, set()) | {float(n) for n in WINDOW_NUMBERS}
    for raw in _NUM.findall(text):
        t = abs(float(raw.replace(",", "")))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        tol = 0.5 * 10 ** -dec + 1e-9
        if not any(abs(t - round(a, dec)) <= tol for a in allowed):
            problems.append(f"ungrounded number: {raw}")
    low = text.lower()
    for pat in FORBIDDEN:
        if re.search(pat, low):
            problems.append(f"forbidden claim pattern: {pat}")
    return not problems, problems


# ----------------------------------------------------------------------------- llm
PROMPT = """You are writing a short market-data briefing for an energy analyst.
Use ONLY the JSON facts below. Rules:
- 3 to 5 bullet points, one sentence each, plain English.
- Copy numbers exactly as they appear in the facts (same rounding). Do not compute new numbers.
- Describe what the data shows. Do NOT explain causes, make forecasts, or give advice.
- Return a JSON array of strings and nothing else.

FACTS:
{facts}"""


def anthropic_llm(api_key: str, model: str, http: HttpClient) -> Callable[[str], str]:
    def call(prompt: str) -> str:
        resp = http.post_json("https://api.anthropic.com/v1/messages",
                              {"model": model, "max_tokens": 700, "temperature": 0,
                               "messages": [{"role": "user", "content": prompt}]},
                              {"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        return "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    return call


def _parse_list(raw: str) -> list[str]:
    m = re.search(r"\[.*\]", raw, re.S)
    items = json.loads(m.group(0) if m else raw)
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items) or not 1 <= len(items) <= 8:
        raise ValueError("expected a JSON array of 1-8 strings")
    return [i.strip() for i in items]


def generate(facts: dict, llm: Callable[[str], str] | None = None) -> dict:
    rules = rule_insights(facts)
    result = {"method": "rules", "items": [r["text"] for r in rules], "limitations": LIMITATIONS,
              "llm_status": "not configured (rule-based insights only)"}
    if llm is None:
        return result
    try:
        items = _parse_list(llm(PROMPT.format(facts=json.dumps(facts, indent=1))))
        problems = [p for it in items for p in verify_grounding(it, facts)[1]]
        if problems:
            result["llm_status"] = "rejected by grounding check, fell back to rules: " + "; ".join(problems[:5])
            return result
        result.update(method="llm+verified", items=items, llm_status="accepted: all numbers grounded in facts")
    except (FetchError, ValueError, json.JSONDecodeError, KeyError) as e:
        result["llm_status"] = f"LLM call failed, fell back to rules: {e}"
    return result
