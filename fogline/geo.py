"""Place names to coordinates, with no API key.

Open-Meteo's geocoding endpoint is free and keyless, which matters: the whole
tool has to run for anyone who clones the repo.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    admin: str = ""
    country: str = ""

    @property
    def label(self) -> str:
        bits = [self.name]
        if self.admin and self.admin.lower() != self.name.lower():
            bits.append(self.admin)
        return ", ".join(bits)


def _get(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "fogline/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def geocode(name: str, country_code: str = "IN", timeout: float = 10.0, count: int = 10) -> Place:
    """Resolve a place name, preferring the given country and the biggest match."""
    query = urllib.parse.urlencode(
        {"name": name, "count": count, "language": "en", "format": "json"}
    )
    data = _get(f"{GEOCODE_URL}?{query}", timeout)
    results = data.get("results") or []
    if not results:
        raise LookupError(f"no place found for {name!r}")
    if country_code:
        in_country = [r for r in results if r.get("country_code") == country_code]
        if in_country:
            results = in_country
    results.sort(key=lambda r: -(r.get("population") or 0))
    top = results[0]
    return Place(
        name=top.get("name", name),
        lat=float(top["latitude"]),
        lon=float(top["longitude"]),
        admin=top.get("admin1", "") or "",
        country=top.get("country_code", "") or "",
    )
