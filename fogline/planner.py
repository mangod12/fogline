"""Turn a corridor and an hour into a departure recommendation."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .risk import DENSE_FOG_M, FOG_M, Risk, assess
from .route import Route, Sample
from .weather import at

CANDIDATE_START_HOUR = 4
CANDIDATE_END_HOUR = 11
STEP_MINUTES = 30


@dataclass
class Segment:
    km_start: float
    km_end: float
    hour: str
    visibility_m: float | None
    band: str
    score: int

    @property
    def km(self) -> float:
        return round(self.km_end - self.km_start, 1)


@dataclass
class Departure:
    depart: str
    arrive: str
    worst_visibility_m: float | None
    worst_band: str
    worst_at_km: float
    worst_hour: str
    dense_km: float
    fog_km: float
    exposure: float
    segments: list[Segment] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return self.fog_km == 0.0


@dataclass
class Plan:
    origin: str
    destination: str
    date: str
    distance_km: float
    duration_min: float
    speed_kmh: float
    samples: list[Sample]
    corridor: list[dict]
    departures: list[Departure]
    best: Departure | None
    fog_lifts_at: str | None
    advice: str
    source_note: str = ""


def _hour_key(date: str, hour: int) -> str:
    return f"{date}T{hour:02d}:00"


def _shift(date: str, hour: int) -> tuple[str, int]:
    """Add hours, rolling the date when needed."""
    day = datetime.strptime(date, "%Y-%m-%d")
    total = day + timedelta(hours=hour)
    return total.strftime("%Y-%m-%d"), total.hour


def corridor_hours(series: list[dict], date: str) -> list[dict]:
    """Worst visibility anywhere on the corridor, for each hour of the day."""
    hours = []
    for hour in range(24):
        key = _hour_key(date, hour)
        worst = None
        worst_at = None
        for sample, s in zip(series, range(len(series))):
            if key not in (sample.get("time") or []):
                continue
            row = at(sample, key)
            vis = row["visibility"]
            if vis is None:
                continue
            if worst is None or vis < worst:
                worst = vis
                worst_at = s
        if worst is None:
            continue
        risk = assess(worst)
        hours.append(
            {
                "hour": f"{hour:02d}:00",
                "min_visibility_m": worst,
                "band": risk.band,
                "score": risk.score,
                "sample_index": worst_at,
            }
        )
    return hours


def _arrival_hour(date: str, depart_hour: float, km: float, speed_kmh: float) -> tuple[str, str]:
    offset = km / speed_kmh if speed_kmh > 0 else 0.0
    total_minutes = int(round((depart_hour + offset) * 60))
    day, hour = _shift(date, total_minutes // 60)
    return day, f"{hour:02d}:{total_minutes % 60:02d}"


def evaluate(
    date: str,
    samples: list[Sample],
    series: list[dict],
    distance_km: float,
    speed_kmh: float,
    depart_hour: float,
) -> Departure:
    segments: list[Segment] = []
    worst: Risk | None = None
    worst_km = 0.0
    worst_hour = ""
    dense_km = fog_km = exposure = 0.0
    for i in range(len(samples) - 1):
        a, b = samples[i], samples[i + 1]
        mid_km = (a.km + b.km) / 2
        day, hhmm = _arrival_hour(date, depart_hour, mid_km, speed_kmh)
        key = f"{day}T{hhmm[:2]}:00"
        row = at(series[i], key)
        risk = assess(
            row["visibility"],
            row["temperature"],
            row["dew_point"],
            row["wind"],
            row["precip_prob"],
        )
        length = b.km - a.km
        segments.append(
            Segment(
                km_start=a.km,
                km_end=b.km,
                hour=hhmm,
                visibility_m=risk.visibility_m,
                band=risk.band,
                score=risk.score,
            )
        )
        if risk.visibility_m is not None:
            if risk.visibility_m < DENSE_FOG_M:
                dense_km += length
            if risk.visibility_m < FOG_M:
                fog_km += length
            if worst is None or risk.visibility_m < (worst.visibility_m or 1e9):
                worst = risk
                worst_km = mid_km
                worst_hour = hhmm
        exposure += length * risk.score
    total = sum(s.km for s in segments) or 1.0
    _, arrive = _arrival_hour(date, depart_hour, distance_km, speed_kmh)
    depart_minutes = int(round(depart_hour * 60))
    return Departure(
        depart=f"{depart_minutes // 60:02d}:{depart_minutes % 60:02d}",
        arrive=arrive,
        worst_visibility_m=worst.visibility_m if worst else None,
        worst_band=worst.band if worst else "unknown",
        worst_at_km=round(worst_km, 1),
        worst_hour=worst_hour,
        dense_km=round(dense_km, 1),
        fog_km=round(fog_km, 1),
        exposure=round(exposure / total, 1),
        segments=segments,
    )


def plan(
    origin: str,
    destination: str,
    date: str,
    route: Route,
    samples: list[Sample],
    series: list[dict],
    speed_kmh: float | None = None,
) -> Plan:
    speed = speed_kmh or max(30.0, min(90.0, route.average_speed_kmh))
    corridor = corridor_hours(series, date)
    departures: list[Departure] = []
    hour = CANDIDATE_START_HOUR
    while hour <= CANDIDATE_END_HOUR:
        departures.append(evaluate(date, samples, series, route.distance_km, speed, hour))
        hour += STEP_MINUTES / 60.0
    ranked = sorted(departures, key=lambda d: (d.dense_km, d.fog_km, d.exposure, d.depart))
    best = ranked[0] if ranked else None

    lifts_at = None
    for row in corridor:
        hour_int = int(row["hour"][:2])
        if hour_int >= CANDIDATE_START_HOUR and row["min_visibility_m"] >= FOG_M:
            lifts_at = row["hour"]
            break

    has_clean = any(d.fog_km == 0 for d in departures)
    advice = _advice(best, lifts_at, corridor, has_clean)
    return Plan(
        origin=origin,
        destination=destination,
        date=date,
        distance_km=round(route.distance_km, 1),
        duration_min=round(route.distance_km / speed * 60),
        speed_kmh=round(speed, 1),
        samples=samples,
        corridor=corridor,
        departures=departures,
        best=best,
        fog_lifts_at=lifts_at,
        advice=advice,
    )


def _advice(best: Departure | None, lifts_at: str | None, corridor: list[dict], has_clean: bool = True) -> str:
    if best is None:
        return "No forecast data for this corridor yet."
    if not has_clean and best.fog_km > 0:
        text = (
            f"Leave at {best.depart}, or later if you can: no departure between 04:00 and 11:00 misses the "
            f"fog, but {best.depart} meets the least of it, {best.fog_km:.0f} km of the route under 1 km"
        )
        if best.dense_km > 0:
            text += f" and {best.dense_km:.0f} km under 200 m"
        if best.worst_visibility_m is not None:
            text += (
                f", the worst patch near km {best.worst_at_km:.0f} at "
                f"{best.worst_visibility_m:.0f} m around {best.worst_hour}"
            )
        text += "."
        if lifts_at:
            text += f" The corridor clears from about {lifts_at}, so leaving after that is better still."
        else:
            text += " The forecast shows no clear window on this corridor today; consider waiting, or not driving."
        return text
    if best.dense_km == 0 and best.fog_km == 0:
        if any(row["band"] == "dense fog" for row in corridor):
            return (
                "No fog on this corridor while you would be on it, though dense fog is forecast "
                "elsewhere in the day. Any departure works."
            )
        return "No fog forecast on this corridor today. Any departure works."
    where = f"near km {best.worst_at_km:.0f}"
    if best.dense_km > 0:
        text = (
            f"Leave at {best.depart}, not later: dense fog {where} around {best.worst_hour}, "
            f"visibility {best.worst_visibility_m:.0f} m, {best.dense_km:.0f} km of the route under 200 m."
        )
    else:
        text = (
            f"Leave at {best.depart}: fog {where} around {best.worst_hour}, "
            f"visibility {best.worst_visibility_m:.0f} m, {best.fog_km:.0f} km under 1 km."
        )
    if lifts_at:
        text += f" The corridor clears from about {lifts_at}."
    return text
