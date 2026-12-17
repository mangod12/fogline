"""Live airport observations along a corridor.

Forecasts tell you what a model expects. A METAR tells you what a runway is
reporting right now, which is the closest thing to a road-side visibility
reading that is free and public. Airports are not highways, so this is context,
not the answer: the planner still uses the forecast for the whole corridor.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass

METAR_URL = "https://aviationweather.gov/api/data/metar"

# Airports near the winter-fog corridors of north India.
AIRPORTS = {
    "VIDP": ("Delhi", 28.556, 77.100),
    "VIAG": ("Agra", 27.155, 77.960),
    "VILK": ("Lucknow", 26.761, 80.889),
    "VIJP": ("Jaipur", 26.824, 75.812),
    "VIAR": ("Amritsar", 31.710, 74.797),
    "VICG": ("Chandigarh", 30.673, 76.788),
    "VEPT": ("Patna", 25.591, 85.088),
    "VIBS": ("Varanasi", 25.452, 82.859),
    "VABP": ("Bhopal", 23.287, 77.337),
    "VIGG": ("Kangra", 32.165, 76.263),
}

FOG_CODES = {"FG": "fog", "FZFG": "freezing fog", "BR": "mist", "HZ": "haze"}

# The API reports visibility in statute miles; the rest of this code speaks metres.
METRES_PER_MILE = 1609.344


@dataclass(frozen=True)
class Observation:
    icao: str
    airport: str
    visibility_m: float | None
    weather: str
    temperature_c: float | None
    dew_point_c: float | None
    observed_at: str
    raw: str

    @property
    def is_fog(self) -> bool:
        return self.weather in ("fog", "freezing fog") or (
            self.visibility_m is not None and self.visibility_m < 1000
        )


def nearby(lat: float, lon: float, radius_km: float = 120.0, limit: int = 4) -> list[str]:
    from .route import haversine_km

    scored = []
    for icao, (name, alat, alon) in AIRPORTS.items():
        d = haversine_km(lat, lon, alat, alon)
        if d <= radius_km:
            scored.append((d, icao))
    scored.sort()
    return [icao for _, icao in scored[:limit]]


def fetch(icaos: list[str], timeout: float = 20.0) -> list[Observation]:
    if not icaos:
        return []
    query = urllib.parse.urlencode({"ids": ",".join(icaos), "format": "json", "hours": 2})
    req = urllib.request.Request(f"{METAR_URL}?{query}", headers={"User-Agent": "fogline/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rows = json.load(r)
    except Exception:
        return []
    return parse(rows)


def parse(rows) -> list[Observation]:
    """Turn raw METAR rows into observations, one per airport, newest report wins."""
    if isinstance(rows, dict):
        rows = [rows]
    latest: dict[str, dict] = {}
    for row in rows or []:
        icao = row.get("icaoId", "")
        if not icao:
            continue
        if icao not in latest or row.get("reportTime", "") > latest[icao].get("reportTime", ""):
            latest[icao] = row
    out: list[Observation] = []
    for row in latest.values():
        icao = row.get("icaoId", "")
        wx = (row.get("wxString") or "").upper()
        label = ""
        for code, name in FOG_CODES.items():
            if code in wx.split():
                label = name
                break
        vis = row.get("visib")
        out.append(
            Observation(
                icao=icao,
                airport=AIRPORTS.get(icao, (icao,))[0],
                visibility_m=round(float(vis) * METRES_PER_MILE, 1) if vis is not None else None,
                weather=label,
                temperature_c=row.get("temp"),
                dew_point_c=row.get("dewp"),
                observed_at=row.get("reportTime", ""),
                raw=row.get("rawOb", ""),
            )
        )
    return out
