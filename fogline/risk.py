"""Fog risk from visibility, dew point spread and wind.

The bands are the visibility categories forecasters use: dense fog under 200 m,
fog under 500 m, shallow fog under 1000 m, haze under 4000 m. The score exists
only to rank hours against each other; the words come from the measured
visibility, so the label never disagrees with the number beside it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

BANDS = (
    (200.0, "dense fog"),
    (500.0, "fog"),
    (1000.0, "shallow fog"),
    (4000.0, "haze"),
    (float("inf"), "clear"),
)

DENSE_FOG_M = 200.0
FOG_M = 1000.0


@dataclass(frozen=True)
class Risk:
    visibility_m: float | None
    band: str
    score: int
    dew_spread_c: float | None
    wind_kmh: float | None

    @property
    def is_fog(self) -> bool:
        return self.visibility_m is not None and self.visibility_m < FOG_M

    @property
    def is_dense(self) -> bool:
        return self.visibility_m is not None and self.visibility_m < DENSE_FOG_M


def band_for(visibility_m: float | None) -> str:
    if visibility_m is None:
        return "unknown"
    for limit, name in BANDS:
        if visibility_m < limit:
            return name
    return "clear"


def _visibility_score(visibility_m: float) -> float:
    """0 at 10 km and above, 100 at 50 m, log-spaced in between."""
    v = max(50.0, min(10000.0, visibility_m))
    frac = (math.log(10000.0) - math.log(v)) / (math.log(10000.0) - math.log(50.0))
    return max(0.0, min(1.0, frac)) * 100.0


def assess(
    visibility_m: float | None,
    temperature_c: float | None = None,
    dew_point_c: float | None = None,
    wind_kmh: float | None = None,
    precip_prob: float | None = None,
) -> Risk:
    if visibility_m is None:
        return Risk(None, "unknown", 0, None, wind_kmh)
    score = _visibility_score(visibility_m)
    spread = None
    if temperature_c is not None and dew_point_c is not None:
        spread = round(temperature_c - dew_point_c, 1)
        # Air close to saturation keeps fog around; dry air lets it burn off.
        if spread <= 1.0:
            score += 8.0
        elif spread <= 2.5:
            score += 4.0
        elif spread >= 8.0:
            score -= 6.0
    if wind_kmh is not None:
        if wind_kmh >= 20.0:
            score -= 8.0  # mixing lifts fog
        elif wind_kmh <= 4.0:
            score += 3.0  # still air lets radiation fog settle
    if precip_prob is not None and precip_prob >= 60:
        score += 3.0
    return Risk(
        visibility_m=visibility_m,
        band=band_for(visibility_m),
        score=int(round(max(0.0, min(100.0, score)))),
        dew_spread_c=spread,
        wind_kmh=wind_kmh,
    )
