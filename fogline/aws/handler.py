"""Lambda entry point behind a Function URL.

No API Gateway: a Function URL is free, one resource fewer, and returns the page
the same way the local server does. The only AWS state is a cache table.
"""
from __future__ import annotations

from ..cache import DynamoCache
from ..cli import build_plan
from ..server import handle

CACHE = DynamoCache()


def _builder(origin: str, destination: str, day: str):
    return build_plan(origin, destination, day, cache=CACHE)


def lambda_handler(event: dict, context=None) -> dict:
    path = event.get("rawPath") or "/"
    if path == "/favicon.ico":
        return {"statusCode": 204, "headers": {}, "body": ""}
    params = event.get("queryStringParameters") or {}
    query = {k: [v] for k, v in params.items() if v is not None}
    status, content_type, body = handle(path, query, builder=_builder)
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": content_type,
            "Cache-Control": "public, max-age=300",
            "Referrer-Policy": "no-referrer",
        },
        "body": body,
    }
