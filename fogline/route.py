"""Driving route between two points, resampled into points you can ask weather about."""
from __future__ import annotations

import json
import math
import urllib.request
from dataclasses import dataclass

OSRM_URL = (
    "https://router.project-osrm.org/route/v1/driving/"
    "{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson&alternatives=false"
)

EARTH_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


@dataclass(frozen=True)
class Sample:
    km: float
    lat: float
    lon: float


@dataclass(frozen=True)
class Route:
    points: list[tuple[float, float]]  # (lat, lon)
    distance_km: float
    duration_s: float

    @property
    def average_speed_kmh(self) -> float:
        if self.duration_s <= 0:
            return 60.0
        return self.distance_km / (self.duration_s / 3600.0)


def _get(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "fogline/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fetch_route(lat1: float, lon1: float, lat2: float, lon2: float, timeout: float = 25.0) -> Route:
    url = OSRM_URL.format(lon1=lon1, lat1=lat1, lon2=lon2, lat2=lat2)
    data = _get(url, timeout)
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(f"routing failed: {data.get('code')}")
    route = data["routes"][0]
    coords = route["geometry"]["coordinates"]
    return Route(
        points=[(float(lat), float(lon)) for lon, lat in coords],
        distance_km=float(route["distance"]) / 1000.0,
        duration_s=float(route["duration"]),
    )


def resample(route: Route, every_km: float = 15.0) -> list[Sample]:
    """Walk the route geometry and drop a sample every `every_km` kilometres."""
    if not route.points:
        raise ValueError("route has no geometry")
    samples = [Sample(0.0, *route.points[0])]
    travelled = 0.0
    next_at = every_km
    for (lat1, lon1), (lat2, lon2) in zip(route.points, route.points[1:]):
        seg = haversine_km(lat1, lon1, lat2, lon2)
        if seg <= 0:
            continue
        while travelled + seg >= next_at:
            frac = (next_at - travelled) / seg
            samples.append(
                Sample(
                    km=round(next_at, 1),
                    lat=round(lat1 + (lat2 - lat1) * frac, 5),
                    lon=round(lon1 + (lon2 - lon1) * frac, 5),
                )
            )
            next_at += every_km
        travelled += seg
    end = Sample(route.distance_km, *route.points[-1])
    if samples[-1].km < end.km - 0.5:
        samples.append(end)
    return samples
