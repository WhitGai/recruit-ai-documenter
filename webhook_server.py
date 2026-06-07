"""
Minimal webhook receiver for Slack / Teams intake — stdlib only, zero deps.

Run:
    python webhook_server.py            # listens on :8088
    PORT=9000 python webhook_server.py

Routes:
    POST /slack    Slack Events API (JSON) or slash command (form-encoded)
    POST /teams    Teams Bot Framework activity (JSON)
    POST /intake   manual JSON: {"text": "...", "author": "...", "channel": "..."}
    GET  /health   liveness

This is intentionally framework-free so it runs anywhere with no install. For a
production deployment behind FastAPI/Flask/ASGI, import handle_intake_webhook
from recruit_documenter.webhook and call it the same way — the logic is identical.
Exposing this publicly needs a host + HTTPS; posting replies needs bot tokens
(see .env.example). Receiving and processing already work.
"""

from __future__ import annotations

import json
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from recruit_documenter.webhook import handle_intake_webhook

ROUTES = {"/slack": "slack", "/teams": "teams", "/intake": "manual"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, obj) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        source = ROUTES.get(path)
        if source is None:
            return self._send(404, {"error": f"no route {path}"})

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode() if length else ""
        ctype = self.headers.get("Content-Type", "")

        if "application/x-www-form-urlencoded" in ctype:        # Slack slash command
            payload = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        else:
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON"})

        try:
            result = handle_intake_webhook(source, payload)
        except Exception as e:  # noqa: BLE001
            return self._send(500, {"error": str(e)})

        code, body = result.to_response()
        return self._send(code, body)

    def log_message(self, *args):   # quiet by default
        pass


def main() -> None:
    port = int(os.environ.get("PORT", "8088"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"recruit-ops webhook listening on :{port}  (routes: /slack /teams /intake /health)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
