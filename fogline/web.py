"""The page. Server-rendered HTML, no JavaScript, no build step."""
from __future__ import annotations

import html
from datetime import date as date_cls, timedelta

from .planner import Plan
from .risk import DENSE_FOG_M, FOG_M
from .metar import Observation

BAND_COLOURS = {
    "dense fog": "#1d4ed8",
    "fog": "#3b82f6",
    "shallow fog": "#60a5fa",
    "haze": "#93c5fd",
    "clear": "#e2e8f0",
    "unknown": "#cbd5e1",
}

CSS = """
:root { --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#f8fafc; --card:#ffffff;
        --accent:#1d4ed8; --warn:#b45309; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:16px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
main { max-width:920px; margin:0 auto; padding:32px 20px 64px; }
h1 { font-size:34px; line-height:1.15; margin:0 0 6px; letter-spacing:-0.02em; }
h2 { font-size:15px; text-transform:uppercase; letter-spacing:0.08em; color:var(--muted);
     margin:36px 0 10px; font-weight:600; }
.sub { color:var(--muted); margin:0 0 26px; }
form { display:flex; gap:10px; flex-wrap:wrap; align-items:end; background:var(--card);
       border:1px solid var(--line); border-radius:14px; padding:16px; }
label { display:block; font-size:12px; text-transform:uppercase; letter-spacing:0.06em;
        color:var(--muted); margin-bottom:6px; }
input { font:inherit; padding:10px 12px; border:1px solid var(--line); border-radius:9px;
        background:#fff; min-width:170px; }
button { font:inherit; font-weight:600; padding:11px 20px; border:0; border-radius:9px;
         background:var(--accent); color:#fff; cursor:pointer; }
.answer { background:var(--card); border:1px solid var(--line); border-left:6px solid var(--accent);
          border-radius:14px; padding:20px 22px; margin-top:22px; }
.answer .headline { font-size:26px; font-weight:700; letter-spacing:-0.01em; margin:0 0 8px; }
.answer p { margin:6px 0 0; color:#334155; }
.meta { color:var(--muted); font-size:14px; margin-top:10px; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums;
        background:var(--card); border:1px solid var(--line); border-radius:12px; overflow:hidden; }
th,td { text-align:left; padding:9px 12px; border-bottom:1px solid var(--line); font-size:15px; }
th { font-size:12px; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); }
tr:last-child td { border-bottom:0; }
tr.best td { background:#eff6ff; font-weight:600; }
.chart { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; }
.strip { display:flex; gap:6px; align-items:flex-end; height:150px; }
.col { flex:1; display:flex; flex-direction:column; justify-content:flex-end; align-items:center; height:100%; }
.bar { width:100%; border-radius:5px 5px 0 0; }
.val { font-size:11px; color:#334155; margin-bottom:4px; font-variant-numeric:tabular-nums; }
.hour { font-size:11px; color:var(--muted); margin-top:6px; }
.legend { display:flex; gap:14px; flex-wrap:wrap; margin-top:10px; font-size:12px; color:var(--muted); }
.legend i { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:5px; vertical-align:middle; }
.obs { display:flex; gap:12px; flex-wrap:wrap; }
.obs div { background:var(--card); border:1px solid var(--line); border-radius:12px;
           padding:12px 14px; min-width:210px; }
.obs b { display:block; font-size:15px; }
.obs span { color:var(--muted); font-size:13px; }
.obs code { display:block; margin-top:8px; font-size:11px; color:var(--muted); word-break:break-word; }
footer { margin-top:44px; color:var(--muted); font-size:13px; }
a { color:var(--accent); }
"""


def _e(text) -> str:
    return html.escape(str(text), quote=True)


def _metres(v: float | None) -> str:
    if v is None:
        return "n/a"
    if v < 1000:
        return f"{v:.0f} m"
    return f"{v/1000:.1f} km"


def _strip(plan: Plan) -> str:
    rows = [r for r in plan.corridor if 4 <= int(r["hour"][:2]) <= 13]
    if not rows:
        return "<p>No hourly forecast for this corridor.</p>"
    cols = []
    for r in rows:
        # Bar height maps visibility on a log scale: 10 km is short, 50 m is tall.
        import math

        v = max(50.0, min(10000.0, r["min_visibility_m"]))
        frac = (math.log(10000.0) - math.log(v)) / (math.log(10000.0) - math.log(50.0))
        height = max(6, round(frac * 96))
        colour = BAND_COLOURS.get(r["band"], "#cbd5e1")
        cols.append(
            f'<div class="col"><div class="val">{_metres(r["min_visibility_m"])}</div>'
            f'<div class="bar" style="height:{height}px;background:{colour}" '
            f'title="{_e(r["hour"])} · {_metres(r["min_visibility_m"])} · {_e(r["band"])}"></div>'
            f'<div class="hour">{_e(r["hour"][:5])}</div></div>'
        )
    legend = "".join(
        f'<span><i style="background:{colour}"></i>{name}</span>'
        for name, colour in (("dense fog", BAND_COLOURS["dense fog"]), ("fog", BAND_COLOURS["fog"]),
                             ("shallow fog", BAND_COLOURS["shallow fog"]), ("haze", BAND_COLOURS["haze"]),
                             ("clear", BAND_COLOURS["clear"]))
    )
    return '<div class="strip">' + "".join(cols) + '</div><div class="legend">' + legend + "</div>"


def render_page(plan: Plan | None, observations: list[Observation], error: str | None = None,
                form: dict | None = None) -> str:
    form = form or {}
    default_date = (date_cls.today() + timedelta(days=1)).isoformat()
    body = []
    body.append("<h1>Fogline</h1>")
    body.append(
        '<p class="sub">North India loses its mornings to fog. This tells you which departure '
        "window keeps you out of the worst of it, using the forecast for every point along your route.</p>"
    )
    body.append(
        "<form method=\"get\" action=\"/plan\">"
        f'<div><label for="from">From</label><input id="from" name="from" value="{_e(form.get("from",""))}" placeholder="Delhi" required></div>'
        f'<div><label for="to">To</label><input id="to" name="to" value="{_e(form.get("to",""))}" placeholder="Agra" required></div>'
        f'<div><label for="date">Date</label><input id="date" name="date" type="date" value="{_e(form.get("date", default_date))}"></div>'
        '<div><button type="submit">Plan the drive</button></div>'
        "</form>"
    )
    if error:
        body.append(f'<div class="answer" style="border-left-color:#b91c1c"><p class="headline">That did not work</p><p>{_e(error)}</p></div>')

    if plan and plan.best:
        best = plan.best
        body.append('<div class="answer">')
        body.append(f'<p class="headline">Leave at {_e(best.depart)}</p>')
        body.append(f"<p>{_e(plan.advice)}</p>")
        body.append(
            f'<p class="meta">{_e(plan.origin)} to {_e(plan.destination)} · {plan.distance_km:.0f} km · '
            f"about {plan.duration_min} min · arrive {_e(best.arrive)} · {_e(plan.date)}</p>"
        )
        body.append("</div>")

        body.append("<h2>Visibility along the corridor, by hour</h2>")
        body.append(f'<div class="chart">{_strip(plan)}')
        body.append(
            '<p class="meta">Taller and bluer means worse: the worst point anywhere on the route at that hour. '
            f"Dense fog is under {DENSE_FOG_M:.0f} m, fog under {FOG_M/1000:.0f} km.</p></div>"
        )

        body.append("<h2>Every departure in the morning</h2>")
        body.append("<table><tr><th>Depart</th><th>Arrive</th><th>Worst visibility</th><th>Where</th>"
                    "<th>Under 200 m</th><th>Under 1 km</th></tr>")
        for d in plan.departures:
            cls = ' class="best"' if d is best else ""
            body.append(
                f"<tr{cls}><td>{_e(d.depart)}</td><td>{_e(d.arrive)}</td>"
                f"<td>{_metres(d.worst_visibility_m)}</td><td>km {d.worst_at_km:.0f}</td>"
                f"<td>{d.dense_km:.0f} km</td><td>{d.fog_km:.0f} km</td></tr>"
            )
        body.append("</table>")

    if observations:
        body.append("<h2>What the airports are reporting right now</h2>")
        body.append('<div class="obs">')
        for o in observations:
            body.append(
                f'<div><b>{_e(o.airport)} <span>{_e(o.icao)}</span></b>'
                f"<span>{_metres(o.visibility_m)} · {_e(o.weather or 'no significant weather')}</span>"
                f"<code>{_e(o.raw)}</code></div>"
            )
        body.append("</div>")

    body.append(
        "<footer>Visibility comes from Open-Meteo's hourly forecast, sampled along the driving route "
        "from OSRM. Airport observations are METAR reports, which are a runway's view, not a highway's. "
        "This is advice, not a guarantee: fog moves, and the worst patches are often between the points "
        "sampled. Built for Winter Hacks 2026. Source: "
        '<a href="https://github.com/mangod12/fogline">github.com/mangod12/fogline</a>.</footer>'
    )
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Fogline</title><style>" + CSS + "</style></head><body><main>"
        + "".join(body)
        + "</main></body></html>"
    )
