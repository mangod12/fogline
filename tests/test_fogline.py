"""Tests run offline: every network response is a recorded fixture."""
from __future__ import annotations

import json
import os
import unittest

from fogline import metar
from fogline.planner import corridor_hours, evaluate, plan
from fogline.risk import assess, band_for
from fogline.route import Route, haversine_km, resample
from fogline.weather import at

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "corridor_delhi_agra.json")


def load():
    with open(FIXTURE) as fh:
        return json.load(fh)


class Fixture:
    data = load()
    route = Route(
        points=[(lat, lon) for lat, lon in data["route"]["points"]],
        distance_km=data["route"]["distance_km"],
        duration_s=data["route"]["duration_s"],
    )
    samples = resample(route, 15.0)
    series = [
        {
            "time": item["hourly"]["time"],
            "visibility": item["hourly"]["visibility"],
            "temperature": item["hourly"]["temperature_2m"],
            "dew_point": item["hourly"]["dew_point_2m"],
            "wind": item["hourly"]["wind_speed_10m"],
            "precip_prob": item["hourly"]["precipitation_probability"],
        }
        for item in data["weather_2026-12-23"]
    ]
    metars = data["metar"]


class TestGeometry(unittest.TestCase):
    def test_haversine_matches_a_known_distance(self):
        # Delhi to Agra is a little over 200 km as the crow flies.
        d = haversine_km(28.6139, 77.2090, 27.1767, 78.0081)
        self.assertTrue(170 < d < 200, d)

    def test_resample_spacing_and_ends(self):
        samples = Fixture.samples
        self.assertGreaterEqual(len(samples), 10)
        self.assertEqual(samples[0].km, 0.0)
        self.assertAlmostEqual(samples[-1].km, Fixture.route.distance_km, places=1)
        gaps = [b.km - a.km for a, b in zip(samples, samples[1:])]
        self.assertGreaterEqual(min(gaps), 1.0)
        self.assertLessEqual(max(gaps), 15.1)


class TestRisk(unittest.TestCase):
    def test_bands_follow_visibility_categories(self):
        self.assertEqual(band_for(150), "dense fog")
        self.assertEqual(band_for(300), "fog")
        self.assertEqual(band_for(800), "shallow fog")
        self.assertEqual(band_for(2500), "haze")
        self.assertEqual(band_for(9000), "clear")
        self.assertEqual(band_for(None), "unknown")

    def test_score_falls_as_visibility_improves(self):
        scores = [assess(v).score for v in (100, 400, 900, 2000, 8000)]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_saturated_still_air_scores_worse_than_dry_windy_air(self):
        damp = assess(700, temperature_c=8.0, dew_point_c=7.6, wind_kmh=2)
        dry = assess(700, temperature_c=8.0, dew_point_c=-2.0, wind_kmh=25)
        self.assertGreater(damp.score, dry.score)

    def test_unknown_visibility_does_not_claim_a_band(self):
        r = assess(None)
        self.assertEqual(r.band, "unknown")
        self.assertFalse(r.is_fog)


class TestWeatherAt(unittest.TestCase):
    def test_picks_the_hour_asked_for(self):
        series = Fixture.series[0]
        row = at(series, "2026-12-23T05:00")
        self.assertEqual(row["time"], "2026-12-23T05:00")
        self.assertIsNotNone(row["visibility"])

    def test_out_of_range_hour_clamps_instead_of_crashing(self):
        series = Fixture.series[0]
        row = at(series, "2026-12-30T05:00")
        self.assertEqual(row["time"], series["time"][-1])


class TestPlanner(unittest.TestCase):
    def setUp(self):
        self.plan = plan(
            "Delhi", "Agra", "2026-12-23", Fixture.route, Fixture.samples, Fixture.series
        )

    def test_corridor_reports_the_worst_point_per_hour(self):
        rows = corridor_hours(Fixture.series, "2026-12-23")
        self.assertTrue(rows)
        morning = [r for r in rows if r["hour"] in ("05:00", "06:00")]
        self.assertTrue(morning)
        self.assertLess(morning[0]["min_visibility_m"], 200)

    def test_early_departure_meets_dense_fog(self):
        early = evaluate("2026-12-23", Fixture.samples, Fixture.series, Fixture.route.distance_km, 80.0, 5.0)
        self.assertGreater(early.dense_km, 0)
        self.assertEqual(early.worst_band, "dense fog")

    def test_late_departure_avoids_dense_fog(self):
        late = evaluate("2026-12-23", Fixture.samples, Fixture.series, Fixture.route.distance_km, 80.0, 10.5)
        self.assertEqual(late.dense_km, 0)

    def test_best_departure_is_later_than_the_fog(self):
        best = self.plan.best
        self.assertIsNotNone(best)
        self.assertGreaterEqual(int(best.depart[:2]), 9)

    def test_advice_names_a_departure_time(self):
        self.assertIn("Leave at", self.plan.advice)
        self.assertIn(self.plan.best.depart, self.plan.advice)

    def test_advice_says_where_the_worst_patch_is(self):
        self.assertIn("worst patch near km", self.plan.advice)
        self.assertIn(f"{self.plan.best.worst_at_km:.0f}", self.plan.advice)

    def test_departure_list_covers_the_morning(self):
        times = [d.depart for d in self.plan.departures]
        self.assertEqual(times[0], "04:00")
        self.assertEqual(times[-1], "11:00")
        self.assertIn("07:30", times)

    def test_arrival_is_after_departure(self):
        for d in self.plan.departures:
            self.assertLess(d.depart, d.arrive)


class TestMetar(unittest.TestCase):
    def test_one_observation_per_airport_newest_report_wins(self):
        obs = metar.parse(Fixture.metars)
        icaos = [o.icao for o in obs]
        self.assertEqual(len(icaos), len(set(icaos)))
        self.assertLess(len(obs), len(Fixture.metars))
        delhi = [o for o in obs if o.icao == "VIDP"][0]
        reports = [r["reportTime"] for r in Fixture.metars if r["icaoId"] == "VIDP"]
        self.assertEqual(delhi.observed_at, max(reports))

    def test_visibility_is_converted_from_miles_to_metres(self):
        obs = metar.parse([{"icaoId": "VIDP", "reportTime": "2026-12-23T00:30:00Z", "visib": 1.0,
                            "wxString": "HZ", "rawOb": "x"}])
        self.assertAlmostEqual(obs[0].visibility_m, 1609.3, places=1)

    def test_fog_code_is_recognised(self):
        obs = metar.parse([{
            "icaoId": "VIDP", "reportTime": "2026-12-23T00:30:00Z", "visib": 0.03,
            "wxString": "FG", "temp": 8, "dewp": 8,
            "rawOb": "METAR VIDP 230030Z 00000KT 0050 FG VV002 08/08 Q1015",
        }])
        self.assertTrue(obs[0].is_fog)
        self.assertEqual(obs[0].weather, "fog")
        self.assertLess(obs[0].visibility_m, 200)

    def test_nearby_airports_are_ordered_by_distance(self):
        near = metar.nearby(28.61, 77.21, radius_km=200)
        self.assertIn("VIDP", near)
        self.assertEqual(near[0], "VIDP")


if __name__ == "__main__":
    unittest.main()
