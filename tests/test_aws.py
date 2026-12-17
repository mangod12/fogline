"""The AWS path, tested against fakes: no credentials, no network, no deploy."""
from __future__ import annotations

import json
import unittest
from dataclasses import asdict

from fogline.aws import handler as handler_module
from fogline.cache import DynamoCache, MemoryCache
from fogline.server import handle

from .test_fogline import Fixture
from fogline.planner import plan


def fake_builder(origin, destination, day):
    p = plan("Delhi", "Agra", "2026-12-23", Fixture.route, Fixture.samples, Fixture.series)
    return p, []


class TestHandler(unittest.TestCase):
    def event(self, path="/", **params):
        return {"rawPath": path, "queryStringParameters": {k: v for k, v in params.items()} or None}

    def test_front_page_is_html(self):
        status, ctype, body = handle("/", {}, builder=fake_builder)
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("Fogline", body)

    def test_plan_page_renders_the_recommendation(self):
        status, _, body = handle("/plan", {"from": ["Delhi"], "to": ["Agra"], "date": ["2026-12-23"]},
                                 builder=fake_builder)
        self.assertEqual(status, 200)
        self.assertIn("Leave at", body)
        self.assertIn("dense fog", body)

    def test_api_returns_json(self):
        status, ctype, body = handle("/api/plan", {"from": ["Delhi"], "to": ["Agra"], "date": ["2026-12-23"]},
                                     builder=fake_builder)
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["best"]["depart"], "10:30")

    def test_missing_destination_is_a_400(self):
        status, _, body = handle("/plan", {"from": ["Delhi"]}, builder=fake_builder)
        self.assertEqual(status, 400)
        self.assertIn("destination", body)

    def test_upstream_failure_is_reported_not_raised(self):
        def boom(origin, destination, day):
            raise RuntimeError("routing failed")

        status, _, body = handle("/plan", {"from": ["Delhi"], "to": ["Agra"], "date": ["2026-12-23"]}, builder=boom)
        self.assertEqual(status, 502)
        self.assertIn("routing failed", body)

    def test_lambda_handler_wraps_the_same_page(self):
        original = handler_module._builder
        handler_module._builder = fake_builder
        try:
            res = handler_module.lambda_handler(self.event("/plan", **{"from": "Delhi", "to": "Agra", "date": "2026-12-23"}))
        finally:
            handler_module._builder = original
        self.assertEqual(res["statusCode"], 200)
        self.assertIn("Leave at", res["body"])
        self.assertIn("Content-Type", res["headers"])


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, Key):
        item = self.items.get(Key["pk"])
        return {"Item": item} if item else {}

    def put_item(self, Item):
        self.items[Item["pk"]] = Item


class TestCache(unittest.TestCase):
    def test_memory_cache_round_trips(self):
        c = MemoryCache()
        c.put("k", {"a": 1})
        self.assertEqual(c.get("k"), {"a": 1})
        self.assertIsNone(c.get("missing"))

    def test_expired_entry_is_not_returned(self):
        c = MemoryCache()
        c.put("k", {"a": 1}, ttl_s=-1)
        self.assertIsNone(c.get("k"))

    def test_dynamo_cache_round_trips_against_a_fake_table(self):
        c = DynamoCache(table_name="fake")
        c._table = FakeTable()
        c.put("k", {"b": 2})
        self.assertEqual(c.get("k"), {"b": 2})

    def test_dynamo_cache_without_a_table_is_silent(self):
        c = DynamoCache(table_name="")
        self.assertIsNone(c.get("anything"))
        c.put("anything", {"x": 1})  # must not raise


if __name__ == "__main__":
    unittest.main()
