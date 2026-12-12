"""Self-contained HTML price briefing, written for a business reader.

Order: headline findings -> per-commodity "what changed / how unusual" with the chart beside the numbers
-> same months in different years -> long-term view -> Brent vs WTI gap -> data checks -> method.
Works offline (no external scripts), light/dark, mobile; click any chart to enlarge it.
"""
from __future__ import annotations

import html

import numpy as np
import pandas as pd

from .insights import nice_date
from .metrics import monthly_average, seasonal_monthly

E = html.escape
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

CSS = """
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#5f5f5f;
--grid:#e6e6e6;--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--old:#c9c9c4;--mid:#9aa7b8;--prev:#5f5f5a;
--good:#0a7d2c;--warn:#a35f00;--bad:#c62828;}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
--surface-2:#232323;--text-primary:#efefef;--text-secondary:#a8a8a8;--grid:#353535;--series-1:#338ced;--series-2:#e76624;
--series-3:#00a888;--old:#4a4a47;--mid:#6f7d90;--prev:#b3b3ae;--good:#3fbf62;--warn:#e0a030;--bad:#ef6b6b;}}
body{margin:0;background:#ffffff}
@media (prefers-color-scheme: dark){body{background:#191919}}
.viz-root{font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--surface-1);color:var(--text-primary);
max-width:1100px;margin:0 auto;padding:28px 20px 64px}
h1{font-size:26px;margin:0 0 4px} h2{font-size:20px;margin:40px 0 6px} h3{font-size:17px;margin:0 0 2px}
.sub,.lead{color:var(--text-secondary);margin:0 0 14px}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px;margin:10px 0 4px} nav a{color:var(--text-secondary)}
.find{margin:0;padding-left:20px} .find li{margin:6px 0}
.card{background:var(--surface-2);border-radius:12px;padding:16px;margin:14px 0}
.split{display:grid;grid-template-columns:minmax(300px,1fr) minmax(300px,1.15fr);gap:18px;align-items:start}
@media (max-width:760px){.split{grid-template-columns:1fr}}
.split>*,.charts>*{min-width:0} .tw{overflow-x:auto}
@media (max-width:520px){.nowcol{display:none} th,td{padding:6px 5px}}
.ends{display:flex;justify-content:space-between;gap:10px;font-size:12px;color:var(--text-secondary);margin-top:-22px}
.price{font-size:30px;font-weight:650;margin:4px 0 6px} .about{color:var(--text-secondary);font-size:13.5px;margin:0 0 8px}
table{border-collapse:collapse;width:100%;font-size:13.5px;margin-top:10px} th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid)}
th{color:var(--text-secondary);font-weight:600} td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.up{color:var(--good)} .down{color:var(--bad)} .PASS{color:var(--good)} .WARN{color:var(--warn)} .FAIL{color:var(--bad)}
.note{font-size:12.5px;color:var(--text-secondary);margin:8px 0 0}
td .note{margin:0}
.range{position:relative;height:8px;border-radius:4px;background:var(--grid);margin:18px 0 30px}
.ends span:last-child{text-align:right}
.range i{position:absolute;top:-5px;width:4px;height:18px;border-radius:2px;background:var(--text-primary)}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}
.chart{background:var(--surface-2);border-radius:12px;padding:12px 12px 6px;cursor:zoom-in}
.card .chart{background:var(--surface-1)}
.chart.big{grid-column:1/-1;cursor:zoom-out} .charts.one{grid-template-columns:1fr}
.chart.big svg{width:100%}
.chart h4{font-size:14px;margin:0 0 2px;font-weight:600} .chart .cap{font-size:12.5px;color:var(--text-secondary);margin:0 0 4px}
svg{max-width:100%;height:auto;display:block} svg text{fill:var(--text-secondary);font-size:11px} svg .lbl{font-size:11.5px;font-weight:600}
.hit{fill:transparent} .hit:hover{fill:var(--text-primary);fill-opacity:.18}
.legend{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 6px}
.legend button{font:inherit;font-size:12.5px;border:1px solid var(--grid);background:var(--surface-1);color:var(--text-primary);
border-radius:14px;padding:2px 10px;cursor:pointer;display:flex;align-items:center;gap:6px}
.legend button[aria-pressed=false]{opacity:.45;text-decoration:line-through}
.sw{width:14px;height:3px;border-radius:2px;display:inline-block}
.hide{display:none}
details summary{cursor:pointer;color:var(--text-secondary);margin:6px 0} code{font-size:12px}
.foot{color:var(--text-secondary);font-size:12.5px;margin-top:40px}
"""

JS = """
document.querySelectorAll('.chart').forEach(c=>c.addEventListener('click',e=>{
  if(e.target.closest('button'))return; c.classList.toggle('big');}));
document.querySelectorAll('.legend button').forEach(b=>b.addEventListener('click',()=>{
  const on=b.getAttribute('aria-pressed')!=='true'; b.setAttribute('aria-pressed',on);
  b.closest('.chart').querySelectorAll('[data-k="'+b.dataset.k+'"]').forEach(n=>n.classList.toggle('hide',!on));}));
"""


def usd(x, d=2):
    return "n/a" if x is None else (f"−${abs(x):,.{d}f}" if x < 0 else f"${x:,.{d}f}")


def signed_usd(x, d=2):
    return "n/a" if x is None else (f"+${x:,.{d}f}" if x >= 0 else f"−${abs(x):,.{d}f}")


def signed_pct(x, d=1):
    return "n/a" if x is None else (f"+{x:.{d}f}%" if x >= 0 else f"−{abs(x):.{d}f}%")


def cls(x):
    return "" if x is None else "up" if x > 0 else "down" if x < 0 else ""


def _ticks(lo, hi, n=4):
    step = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(step)) if step > 0 else 1
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= step), default=step)
    start = np.ceil(lo / step) * step
    return list(np.arange(start, hi + 1e-9, step))


def svg_chart(lines, *, unit, w=640, h=260, x_kind="date", xlim=None, marks=(), zero=False):
    """lines: list of dicts {key,label,x,y,color,width,dash,end_label}; x is a Timestamp or a month number 1-12."""
    pl, pr, pt, pb = 52, 70, 14, 26
    xs = [x for l in lines for x in l["x"]]
    ys = [y for l in lines for y in l["y"]]
    x0, x1 = xlim if xlim else (min(xs), max(xs))
    lo, hi = min(ys), max(ys)
    if zero:
        lo = min(lo, 0)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    num = (lambda t: t.value) if x_kind == "date" else (lambda t: float(t))
    sx = lambda t: pl + (num(t) - num(x0)) / ((num(x1) - num(x0)) or 1) * (w - pl - pr)
    sy = lambda v: pt + (hi - v) / (hi - lo) * (h - pt - pb)
    def fmt(v):
        v = 0.0 if abs(v) < 1e-9 else v
        sign = "−" if v < 0 else ""
        return f"{sign}${abs(v):,.0f}" if abs(v) >= 10 or v == 0 else f"{sign}${abs(v):,.1f}"
    g = "".join(f'<line x1="{pl}" x2="{w-pr}" y1="{sy(t):.1f}" y2="{sy(t):.1f}" stroke="var(--grid)"/>'
                f'<text x="{pl-6}" y="{sy(t)+4:.1f}" text-anchor="end">{fmt(t)}</text>' for t in _ticks(lo, hi))
    if zero and lo < 0 < hi:
        g += f'<line x1="{pl}" x2="{w-pr}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="var(--text-secondary)"/>'
    if x_kind == "month":
        xt = "".join(f'<text x="{sx(m):.1f}" y="{h-8}" text-anchor="middle">{MONTHS[m-1]}</text>' for m in range(1, 13))
    else:
        span = (x1 - x0).days
        freq = "YS" if span > 1500 else "QS" if span > 400 else "MS"
        ticks = pd.date_range(x0, x1, freq=freq)
        room = max(2, int((w - pl - pr) / 70))  # about one label per 70 px, so labels never overlap
        ticks = ticks[::-(-len(ticks) // room)] if len(ticks) > room else ticks
        lab = lambda m: m.strftime("%Y") if freq == "YS" else m.strftime("%b %Y") if (m.month == 1 or m == ticks[0]) else m.strftime("%b")
        xt = "".join(f'<text x="{sx(m):.1f}" y="{h-8}" text-anchor="middle">{lab(m)}</text>' for m in ticks)
    # end labels: keep at least 13 px apart vertically so they never overlap
    ends = sorted((sy(l["y"][-1]), id(l)) for l in lines if l.get("end_label") and not l.get("hidden"))
    label_y, prev = {}, -1e9
    for y, k in ends:
        label_y[k] = prev = max(y, prev + 13)
    for l in lines:
        label_y.setdefault(id(l), sy(l["y"][-1]))
    body = ""
    for l in lines:
        pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(l["x"], l["y"]))
        dash = f' stroke-dasharray="{l["dash"]}"' if l.get("dash") else ""
        hid = ' class="hide"' if l.get("hidden") else ""
        body += (f'<g data-k="{E(str(l.get("key", "")))}"{hid}><polyline points="{pts}" fill="none" stroke="{l["color"]}" '
                 f'stroke-width="{l.get("width", 2)}" stroke-linejoin="round"{dash}/>')
        if l.get("end_label"):
            ex = l["x"][-1]
            body += f'<text class="lbl" x="{sx(ex)+6:.1f}" y="{label_y[id(l)]+4:.1f}" style="fill:{l["color"]}">{E(l["end_label"])}</text>'
        step = max(1, len(l["x"]) // 150)
        for x, y in list(zip(l["x"], l["y"]))[::step]:
            xl = MONTHS[int(x) - 1] if x_kind == "month" else nice_date(str(x.date()))
            body += (f'<circle class="hit" cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="6"><title>{E(l["label"])} · {xl}: '
                     f'{usd(y)} {E(unit)}</title></circle>')
        body += "</g>"
    for x, y, txt, where in marks:  # labelled comparison points; where = above | below | right
        tx, ty, anchor = ((sx(x) + 8, sy(y) + 4, "start") if where == "right" else
                          (sx(x), sy(y) + 17, "middle") if where == "below" else (sx(x), sy(y) - 9, "middle"))
        body += (f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="4" fill="var(--surface-1)" stroke="var(--text-primary)" stroke-width="1.5"/>'
                 f'<text class="lbl" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" style="fill:var(--text-primary)">{E(txt)}</text>')
    return f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="line chart, {E(unit)}">{g}{xt}{body}</svg>'


def _chart(title, cap, svg, legend=""):
    return f'<div class="chart" title="Click to enlarge"><h4>{title}</h4><p class="cap">{cap}</p>{legend}{svg}</div>'


def commodity_section(i, s, d, mt, insight_lines):
    per = s.get("unit_long", s["unit"])
    rows = ""
    for k, label, defn in (("1w", "Week over week", "7 days"), ("1m", "Month over month", "30 days"),
                           ("1y", "Year over year", "365 days")):
        rows += (f'<tr><td>{label}</td>'
                 f'<td>{nice_date(mt.get(f"prev_{k}_date"))}</td><td class="n">{usd(mt.get(f"prev_{k}"))}</td>'
                 f'<td class="n nowcol">{usd(mt["last"])}</td><td class="n {cls(mt.get(f"chg_{k}_abs"))}">{signed_usd(mt.get(f"chg_{k}_abs"))}</td>'
                 f'<td class="n {cls(mt.get(f"chg_{k}_pct"))}">{signed_pct(mt.get(f"chg_{k}_pct"))}</td></tr>')
    table = (f'<div class="tw"><table><tr><th>Comparison</th><th>Compared with</th><th class="n">Then</th><th class="n nowcol">Now</th>'
             f'<th class="n">Change</th><th class="n">Change %</th></tr>{rows}</table></div>'
             f'<p class="note">Each row compares the latest close with the last trading day on or before 7, 30 or 365 '
             f'calendar days earlier (markets close at weekends and on holidays). Prices in US dollars per {E(per)}.</p>')
    pos = mt.get("pos_in_52w_range_pct")
    rng = ""
    if pos is not None:
        start = nice_date(str((pd.Timestamp(mt["last_date"]) - pd.Timedelta(days=364)).date()))
        rng = (f'<p class="note" style="margin-top:14px"><b>Highest and lowest prices over the past year</b> '
               f'(daily closing prices, {start} to {nice_date(mt["last_date"])})</p>'
               f'<div class="range" role="img" aria-label="today is {pos:.0f}% of the way from the lowest to the highest price of the year">'
               f'<i style="left:calc({pos:.1f}% - 2px)"></i>'
               f'</div><div class="ends"><span>Lowest {usd(mt["low_52w"])}<br>{nice_date(mt["low_52w_date"])}</span>'
               f'<span>Highest {usd(mt["high_52w"])}<br>{nice_date(mt["high_52w_date"])}</span></div>'
               f'<p class="note">Today ({usd(mt["last"])}) is {pos:.0f}% of the way from the year\'s lowest to its highest price.</p>')
    recent = d[d["date"] > d["date"].max() - pd.Timedelta(days=120)]
    marks = [(pd.Timestamp(mt[f"prev_{k}_date"]), mt[f"prev_{k}"], lab, pos_) for k, lab, pos_ in
             (("1m", "month ago", "above"), ("1w", "week ago", "below"))
             if mt.get(f"prev_{k}_date") and pd.Timestamp(mt[f"prev_{k}_date"]) >= recent["date"].min()]
    marks.append((recent["date"].iloc[-1], recent["value"].iloc[-1], "now", "right"))
    svg = svg_chart([{"key": s["id"], "label": s["name"], "x": list(recent["date"]), "y": list(recent["value"]),
                      "color": f"var(--series-{i})", "width": 2.2}], unit=s["unit"], marks=marks, w=560, h=300)
    chart = _chart(f'{E(s["name"])}: last 4 months', f'Daily closing price in US dollars per {E(per)}. '
                   f'Hover for exact values; click to enlarge.', svg)
    fl = "".join(f"<li>{E(t)}</li>" for t in insight_lines)
    return (f'<section class="card" id="{s["id"]}"><div class="split"><div>'
            f'<h3>{E(s["name"])}</h3><p class="about">{E(s.get("about", ""))}</p>'
            f'<div class="price">{usd(mt["last"])} <span style="font-size:15px;font-weight:400;color:var(--text-secondary)">'
            f'per {E(per)} · {nice_date(mt["last_date"])}</span></div>'
            f'{table}{rng}</div><div>{chart}<ul class="find" style="margin-top:10px">{fl}</ul></div></div></section>')


def seasonal_chart(i, s, d):
    sm = seasonal_monthly(d, years=6)
    years = sorted(int(y) for y in sm["year"].unique())
    cur, last_date = years[-1], d["date"].max()
    lines, legend = [], ""
    for y in years:
        g = sm[sm["year"] == y]
        color, width = ((f"var(--series-{i})", 3) if y == cur else ("var(--prev)", 2.2) if y == cur - 1
                        else ("var(--mid)", 1.8) if y == cur - 2 else ("var(--old)", 1.5))
        shown = y >= cur - 2  # sensible default: this year and the two before; older years one tap away
        lab = f"{y} (to {nice_date(str(last_date.date()))})" if y == cur else str(y)
        lines.append({"key": f"{s['id']}-{y}", "label": lab, "x": list(g["month"]), "y": list(g["avg"]), "color": color,
                      "width": width, "end_label": str(y), "hidden": not shown})
        legend += (f'<button type="button" data-k="{s["id"]}-{y}" aria-pressed="{str(shown).lower()}"><span class="sw" '
                   f'style="background:{color}"></span>{E(lab)}</button>')
    partial = sm[(sm["year"] == cur) & (sm["month"] == last_date.month)]["days"]
    note = (f'Average closing price per calendar month, {E(s["unit"])}. One line per year; {cur} runs to '
            f'{nice_date(str(last_date.date()))}'
            + (f' ({MONTHS[last_date.month-1]} so far: {int(partial.iloc[0])} trading days).' if len(partial) else '.')
            + ' Tap a year to show or hide it; the three most recent years are shown first.')
    svg = svg_chart(lines, unit=s["unit"], x_kind="month", xlim=(1, 12), zero=bool((sm["avg"] < 0).any()), w=1040, h=340)
    return _chart(f'{E(s["name"])}: same months, different years', note, svg, f'<div class="legend">{legend}</div>')


def plain_check(c: dict) -> str:
    """One plain-English sentence for a warning; the technical detail stays in the full check table."""
    chk, det = c["check"], c["detail"]
    if chk == "no negative prices":
        ex = det.split("(e.g. ")[-1].split(")")[0]
        return f"the history contains a negative closing price ({ex}). It is a real event, so it is kept."
    if chk.startswith("values numeric"):
        return f"a day with no price in the source data was left out ({det})."
    if chk.startswith("Brent-WTI spread"):
        return (f"the gap between Brent and WTI went outside the range treated as normal "
                f"({chk.split('within ')[-1]}): {det}. Flagged for review; the data is kept.")
    return f"{chk}: {det}."


def render(cfg: dict, frames: dict, metrics: dict, checks: list, insights: dict, run: dict) -> str:
    sc = [s for s in cfg["series"] if s["id"] in metrics]
    last = metrics[sc[0]["id"]]["last_date"]
    n = {k: sum(c["status"] == k for c in checks) for k in ("PASS", "WARN", "FAIL")}
    total = sum(n.values())

    # Rule-based insights are placed beside their commodity's numbers; LLM text is not tagged, so it goes in key findings.
    items = insights["items"]
    if insights["method"] == "rules":
        # price level and past-year range are already shown as the table and range bar, so only the extra findings go here
        mine = {s["id"]: [t for t in items if t.startswith(s["name"]) or t.startswith(f"Over the past year {s['name']}")]
                for s in sc}
        by_series = {k: [t for t in v if " closed at " not in t and not t.startswith("Over the past year")] for k, v in mine.items()}
        used = {t for v in mine.values() for t in v}
        general = [t for t in items if t not in used and not t.startswith("Data checks")]
    else:
        by_series, general = {s["id"]: [] for s in sc}, items

    head = ""
    for s in sc:
        mt = metrics[s["id"]]
        pc = mt.get("chg_1m_pctile")
        unusual = (f" (a bigger 30-day move than {pc:.0f}% of those since {mt['first_date'][:4]})"
                   if pc is not None and pc >= 80 else "")
        head += (f'<li><b>{E(s["name"])}</b> closed at {usd(mt["last"])}: {signed_pct(mt["chg_1w_pct"])} week over week, '
                 f'{signed_pct(mt["chg_1m_pct"])} month over month{unusual}, {signed_pct(mt["chg_1y_pct"])} year over year.</li>')
    head += "".join(f"<li>{E(t)}</li>" for t in general)

    sections = "".join(commodity_section(i, s, frames[s["id"]], metrics[s["id"]], by_series[s["id"]])
                       for i, s in enumerate(sc, 1))
    seasonal = "".join(seasonal_chart(i, s, frames[s["id"]]) for i, s in enumerate(sc, 1))

    # Long-term view: crude oils share an axis ($/bbl); gas ($/MMBtu) gets its own. Different units never share an axis.
    groups: dict[str, list] = {}
    for i, s in enumerate(sc, 1):
        groups.setdefault(s["unit"], []).append((i, s))
    long_charts = ""
    for unit, members in groups.items():
        lines = []
        for i, s in members:
            mavg = monthly_average(frames[s["id"]])
            lines.append({"key": s["id"], "label": s["name"], "x": list(mavg["date"]), "y": list(mavg["value"]),
                          "color": f"var(--series-{i})", "end_label": s.get("short", s["name"])})
        first = min(frames[s["id"]]["date"].min() for _, s in members)
        title = " and ".join(s["name"].split(" (")[0] for _, s in members)
        long_charts += _chart(f"{E(title)}: monthly average since {first.year}",
                              f"{E(unit)}. Monthly average of daily closing prices.",
                              svg_chart(lines, unit=unit, zero=True, w=520, h=290))

    gap = ""
    if {"brent", "wti"} <= frames.keys():
        m = frames["brent"].merge(frames["wti"], on="date", suffixes=("_b", "_w"))
        m = m[m["date"] > m["date"].max() - pd.Timedelta(days=365)]
        gap = _chart("Brent minus WTI: past year", "US dollars per barrel. Above zero means Brent cost more than WTI that day.",
                     svg_chart([{"key": "gap", "label": "Brent minus WTI", "x": list(m["date"]),
                                 "y": list(m["value_b"] - m["value_w"]), "color": "var(--text-secondary)"}],
                               unit="$/bbl", zero=True, w=1040, h=300))

    names = {s["id"]: s.get("short", s["name"]) for s in cfg["series"]} | {"brent-wti": "Brent vs WTI"}
    rows = "".join(f'<tr><td>{E(names.get(c["series"], c["series"]))}</td><td>{E(c["check"])}</td>'
                   f'<td class="{c["status"]}">{"✓ passed" if c["status"]=="PASS" else "! warning" if c["status"]=="WARN" else "✗ failed"}</td>'
                   f'<td>{E(c["detail"])}</td></tr>' for c in checks)
    warns = "".join(f'<li><b>{E(names.get(c["series"], c["series"]))}</b>: {E(plain_check(c))}</li>' for c in checks if c["status"] == "WARN")
    label = {"api": "EIA API v2 (live)", "mirror": "public mirror of EIA files (github.com/datasets)",
             "sample": "bundled sample snapshot (not live)"}
    srcs = "".join(f'<li>{E(s["name"])}: EIA series <code>{s["eia"]["series"]}</code> via '
                   f'{label.get(run["sources"][s["id"]]["source"], "?")}; raw file <code>{E(run["sources"][s["id"]]["raw_file"])}</code>, '
                   f'sha256 {run["sources"][s["id"]]["sha256"][:16]}…</li>' for s in sc)
    lim = "".join(f"<li>{E(t)}</li>" for t in insights["limitations"])
    banner = ""
    if any(run["sources"][s["id"]]["source"] == "sample" for s in sc):
        banner = '<p class="sub" style="color:var(--warn)">Built from the bundled sample snapshot, not live data.</p>'
    status = (f"{n['PASS']} of {total} data checks passed, {n['WARN']} warning{'s' if n['WARN'] != 1 else ''}, "
              f"{n['FAIL']} failure{'s' if n['FAIL'] != 1 else ''}")
    defs = "".join(f"<li>{E(s.get('about', s['name']))}</li>" for s in sc)
    nav = "".join(f'<a href="#{s["id"]}">{E(s["name"].split(" (")[0])}</a>' for s in sc)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(cfg['title'])} · {nice_date(last)}</title><style>{CSS}</style></head><body><div class="viz-root">
<h1>{E(cfg['title'])}</h1>
<p class="sub">Daily spot prices from the U.S. Energy Information Administration (EIA), through {nice_date(last)} ·
generated {E(run['run_ts'])} · {status} (<a href="#checks">details</a>)</p>{banner}
<nav><a href="#findings">Key findings</a>{nav}<a href="#seasonal">Same months, different years</a>
<a href="#long">Long-term view</a><a href="#gap">Brent vs WTI</a><a href="#checks">Data checks</a></nav>

<h2 id="findings">Key findings</h2>
<p class="lead">What changed, and how unusual it is. Each commodity's table below shows the exact dates and prices compared.</p>
<ul class="find">{head}</ul>
<details><summary>What the three prices are</summary><ul class="find">{defs}</ul></details>

<h2>What changed, by commodity</h2>
{sections}

<h2 id="seasonal">Same months, different years</h2>
<p class="lead">Each year is drawn on the same January–December axis, so this year can be compared with earlier years month by month.</p>
<div class="charts one">{seasonal}</div>

<h2 id="long">Long-term view</h2>
<p class="lead">The full history, for context. Oil and gas are shown separately because they are priced in different units.</p>
<div class="charts">{long_charts}</div>

<h2 id="gap">Brent vs WTI: the price gap</h2>
<p class="lead">Brent and WTI are both crude oil benchmarks but are priced at different locations, so their prices differ
from day to day; Brent is usually the higher of the two. The chart shows the size of the gap. It does not explain why the gap changes.</p>
<div class="charts one">{gap}</div>

<h2 id="checks">Data checks</h2>
<p class="lead">Before anything is published, every run checks the data: dates, duplicates, missing values, plausible ranges,
freshness, gaps and units. A failed check stops that commodity from being reported. This run: {status}.</p>
<p><b>Warnings</b> are kept and reported, not hidden:</p><ul class="find">{warns or '<li>None.</li>'}</ul>
<details><summary>All {total} checks</summary><div class="tw"><table><tr><th>Series</th><th>Check</th><th>Result</th><th>Detail</th></tr>{rows}</table></div></details>

<h2>Method and sources</h2>
<details><summary>How the numbers are produced, and their limits</summary><ul class="find">{lim}{srcs}
<li>Source: U.S. Energy Information Administration daily spot prices (public domain). EIA is the data provider.</li>
<li>Insights: {E(insights['method'])} ({E(insights['llm_status'])}).</li>
<li>Volatility = standard deviation of daily log returns × √252. An unusual daily move is one more than {cfg['z_threshold']}
standard deviations from the previous year's typical day.</li>
<li>Run {E(run['run_id'])}, status {E(run['status'])}.</li></ul></details>
<p class="foot">Built by Korede, assisted with AI (Claude). Not investment advice.</p>
</div><script>{JS}</script></body></html>"""
