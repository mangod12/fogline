"""A small cache in front of the two free services.

Open-Meteo and OSRM are free and keyless, which means they are also somebody
else's server. A corridor plan costs one routing call and two forecast calls;
caching the result for half an hour keeps a popular link from turning into a
load test, and makes repeat visits fast. Airport observations are never cached:
"right now" has to mean right now.
"""
from __future__ import annotations

import json
import time


class MemoryCache:
    """Process-local cache, used by the CLI and the tests."""

    def __init__(self) -> None:
        self.items: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> dict | None:
        hit = self.items.get(key)
        if not hit:
            return None
        expires_at, payload = hit
        if expires_at < time.time():
            self.items.pop(key, None)
            return None
        return json.loads(payload)

    def put(self, key: str, value: dict, ttl_s: int = 1800) -> None:
        self.items[key] = (time.time() + ttl_s, json.dumps(value))


class DynamoCache:
    """DynamoDB-backed cache for the deployed function. Failures never break a plan."""

    def __init__(self, table_name: str | None = None) -> None:
        import os

        self.table_name = table_name or os.environ.get("CACHE_TABLE", "")
        self._table = None

    def _t(self):
        if self._table is None:
            import boto3  # only present inside Lambda

            self._table = boto3.resource("dynamodb").Table(self.table_name)
        return self._table

    def get(self, key: str) -> dict | None:
        if not self.table_name:
            return None
        try:
            item = self._t().get_item(Key={"pk": key}).get("Item")
            if not item or int(item.get("expires_at", 0)) < int(time.time()):
                return None
            return json.loads(item["payload"])
        except Exception:
            return None

    def put(self, key: str, value: dict, ttl_s: int = 1800) -> None:
        if not self.table_name:
            return
        try:
            self._t().put_item(
                Item={"pk": key, "payload": json.dumps(value), "expires_at": int(time.time()) + ttl_s}
            )
        except Exception:
            pass
