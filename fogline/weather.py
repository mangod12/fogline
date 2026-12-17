"""Hourly visibility and the numbers around it, for many points in one call."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
VARIABLES = ("visibility", "temperature_2m", "dew_point_2m", "wind_speed_10m", "precipitation_probability")


def _get(url: str, timeout: float) -> dict | list:
    req = urllib.request.Request(url, headers={"User-Agent": "fogline/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def hourly_for(
    points: list[tuple[float, float]],
    date: str,
    timezone: str = "Asia/Kolkata",
    timeout: float = 30.0,
    chunk: int = 10,
) -> list[dict]:
    """One dict per point, holding hourly series for `date`.

    Open-Meteo takes comma-separated coordinates, so a corridor is a handful of
    requests rather than one per sample.
    """
    out: list[dict] = []
    for start in range(0, len(points), chunk):
        batch = points[start : start + chunk]
        query = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{lat:.4f}" for lat, _ in batch),
                "longitude": ",".join(f"{lon:.4f}" for _, lon in batch),
                "hourly": ",".join(VARIABLES),
                "start_date": date,
                "end_date": date,
                "timezone": timezone,
            }
        )
        data = _get(f"{FORECAST_URL}?{query}", timeout)
        items = data if isinstance(data, list) else [data]
        for item in items:
            h = item.get("hourly") or {}
            out.append(
                {
                    "time": h.get("time") or [],
                    "visibility": h.get("visibility") or [],
                    "temperature": h.get("temperature_2m") or [],
                    "dew_point": h.get("dew_point_2m") or [],
                    "wind": h.get("wind_speed_10m") or [],
                    "precip_prob": h.get("precipitation_probability") or [],
                    "elevation": item.get("elevation"),
                }
            )
    return out


def at(series: dict, hour: str) -> dict:
    """Values for one ISO hour, e.g. 2026-12-18T06:00. Falls back to the nearest end."""
    times = series.get("time") or []
    if not times:
        raise KeyError("no hourly data")
    if hour not in times:
        hour = times[-1] if hour > times[-1] else times[0]
    i = times.index(hour)

    def pick(key):
        vals = series.get(key) or []
        return vals[i] if i < len(vals) else None

    return {
        "time": hour,
        "visibility": pick("visibility"),
        "temperature": pick("temperature"),
        "dew_point": pick("dew_point"),
        "wind": pick("wind"),
        "precip_prob": pick("precip_prob"),
    }
