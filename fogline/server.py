"""Local server. The same rendering the deployed Lambda uses."""
from __future__ import annotations

import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .cli import build_plan
from .web import render_page


def handle(path: str, query: dict, builder=None) -> tuple[int, str, str]:
    builder = builder or build_plan
    origin = (query.get("from") or [""])[0].strip()
    destination = (query.get("to") or [""])[0].strip()
    day = (query.get("date") or [""])[0].strip()
    if path == "/" and not origin:
        return 200, "text/html; charset=utf-8", render_page(None, [], form={})
    if not origin or not destination:
        return 400, "text/html; charset=utf-8", render_page(
            None, [], error="Give both a starting point and a destination.", form={"from": origin, "to": destination, "date": day}
        )
    try:
        plan, obs = builder(origin, destination, day)
    except Exception as exc:  # surfaced to the page rather than a stack trace
        return 502, "text/html; charset=utf-8", render_page(
            None, [], error=f"{type(exc).__name__}: {exc}", form={"from": origin, "to": destination, "date": day}
        )
    if path == "/api/plan":
        from dataclasses import asdict

        payload = asdict(plan)
        payload["observations"] = [asdict(o) for o in obs]
        return 200, "application/json", json.dumps(payload, default=str)
    return 200, "text/html; charset=utf-8", render_page(
        plan, obs, form={"from": origin, "to": destination, "date": plan.date}
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        try:
            status, ctype, body = handle(parsed.path, query)
        except Exception as exc:
            status, ctype, body = 500, "text/plain", f"{type(exc).__name__}: {exc}"
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def main() -> None:
    port = 8781
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"fogline on http://127.0.0.1:{port}/")
    server.serve_forever()


if __name__ == "__main__":
    main()
