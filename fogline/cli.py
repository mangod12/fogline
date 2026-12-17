"""Command line: plan a departure window for one corridor."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import date as date_cls, timedelta

from . import metar
from .geo import geocode
from .planner import plan
from .route import Route, Sample, fetch_route, resample
from .weather import hourly_for


def build_plan(origin: str, destination: str, day: str, every_km: float = 15.0,
               speed: float | None = None, cache=None):
    a = geocode(origin)
    b = geocode(destination)
    key = f"corridor:{a.lat:.3f},{a.lon:.3f}:{b.lat:.3f},{b.lon:.3f}:{day}:{every_km}"
    cached = cache.get(key) if cache else None
    if cached:
        route = Route(points=[tuple(pt) for pt in cached["route"]["points"]],
                      distance_km=cached["route"]["distance_km"],
                      duration_s=cached["route"]["duration_s"])
        samples = [Sample(km, lat, lon) for km, lat, lon in cached["samples"]]
        series = cached["series"]
    else:
        route = fetch_route(a.lat, a.lon, b.lat, b.lon)
        samples = resample(route, every_km)
        series = hourly_for([(s.lat, s.lon) for s in samples], day)
        if cache:
            cache.put(key, {
                "route": {"points": route.points, "distance_km": route.distance_km, "duration_s": route.duration_s},
                "samples": [[s.km, s.lat, s.lon] for s in samples],
                "series": series,
            })
    if len(series) != len(samples):
        raise RuntimeError(f"expected {len(samples)} forecast series, got {len(series)}")
    p = plan(a.label, b.label, day, route, samples, series, speed_kmh=speed)
    obs = metar.fetch(metar.nearby(a.lat, a.lon) + metar.nearby(b.lat, b.lon))
    return p, obs


def render(p, obs) -> str:
    out = []
    out.append(f"{p.origin}  ->  {p.destination}   {p.date}")
    out.append(f"{p.distance_km} km, about {p.duration_min} min at {p.speed_kmh} km/h, {len(p.samples)} points sampled")
    if obs:
        out.append("")
        out.append("Right now at airports on this corridor:")
        for o in obs:
            vis = f"{o.visibility_m/1000:.1f} km" if o.visibility_m is not None else "n/a"
            out.append(f"  {o.airport:12s} {o.icao}  visibility {vis:8s} {o.weather or 'no significant weather':12s} {o.raw}")
    out.append("")
    out.append("Worst visibility anywhere on the corridor, by hour:")
    for row in p.corridor:
        hour = int(row["hour"][:2])
        if 3 <= hour <= 13:
            bar = "#" * max(1, int(round(row["score"] / 5)))
            out.append(f"  {row['hour']}  {row['min_visibility_m']:8.0f} m  {row['band']:11s} {bar}")
    out.append("")
    out.append("Departure options (worst stretch on the way, and how much of the route is under fog):")
    out.append("  depart  arrive  worst vis   where      under 200 m   under 1 km")
    for d in p.departures:
        vis = f"{d.worst_visibility_m:8.0f} m" if d.worst_visibility_m is not None else "     n/a"
        out.append(
            f"  {d.depart}   {d.arrive}  {vis}  km {d.worst_at_km:5.0f}   {d.dense_km:8.1f} km   {d.fog_km:7.1f} km"
        )
    out.append("")
    out.append("RECOMMENDATION")
    out.append(f"  {p.advice}")
    return "\n".join(out)


def _validate_day(day: str) -> str:
    from datetime import date as _date

    try:
        wanted = _date.fromisoformat(day)
    except ValueError:
        raise SystemExit(f"--date wants YYYY-MM-DD, got {day!r}")
    today = _date.today()
    if wanted < today:
        raise SystemExit(f"{day} is in the past. Fogline plans ahead, not behind.")
    if (wanted - today).days > 15:
        raise SystemExit(
            f"{day} is outside the forecast window. Open-Meteo forecasts about 16 days ahead, "
            f"so the furthest useful date today is {(today + timedelta(days=15)).isoformat()}."
        )
    return day


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fogline", description="Pick the departure window that dodges the fog.")
    ap.add_argument("--from", dest="origin", required=True, help="starting place, e.g. Delhi")
    ap.add_argument("--to", dest="destination", required=True, help="destination, e.g. Agra")
    ap.add_argument("--date", default=(date_cls.today() + timedelta(days=1)).isoformat())
    ap.add_argument("--speed", type=float, default=None, help="average speed in km/h (default: the route's own estimate)")
    ap.add_argument("--every-km", type=float, default=15.0, help="sample the route every N km")
    ap.add_argument("--json", action="store_true", help="emit the whole plan as JSON")
    args = ap.parse_args(argv)

    _validate_day(args.date)
    try:
        p, obs = build_plan(args.origin, args.destination, args.date, args.every_km, args.speed)
    except LookupError as exc:
        raise SystemExit(f"{exc}. Check the spelling, or try the nearest larger town.")
    except Exception as exc:
        raise SystemExit(f"Could not build a plan: {type(exc).__name__}: {exc}")
    if args.json:
        payload = asdict(p)
        payload["observations"] = [asdict(o) for o in obs]
        print(json.dumps(payload, indent=2, default=str))
    else:
        print(render(p, obs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
