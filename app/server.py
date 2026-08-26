from __future__ import annotations

import json
import mimetypes
import os
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .auth import AuthorizationError, principal_from_demo_header
from .config import load_env_file
from .orchestrator import SupportOrchestrator


ROOT = Path(__file__).resolve().parent.parent
load_env_file(ROOT / ".env")
STATIC = ROOT / "web"
STORAGE = Path(os.getenv("PARCELPILOT_STORAGE_DIR", ROOT / "storage"))
AGENT = SupportOrchestrator(STORAGE)


class Handler(SimpleHTTPRequestHandler):
    def _principal(self):
        return principal_from_demo_header(self.headers.get("X-Demo-Role"))

    def _json(self, code: int, body: object) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/context":
            principal = self._principal()
            return self._json(200, {"user": principal.display_name, "role": principal.role})
        if path == "/api/risks":
            try:
                return self._json(200, {"issues": AGENT.risk_scan(self._principal())})
            except AuthorizationError as exc:
                return self._json(403, {"error": str(exc)})
        target = STATIC / ("index.html" if path == "/" else path.lstrip("/"))
        if target.is_file() and target.resolve().is_relative_to(STATIC.resolve()):
            content = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(str(target))[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            return self.wfile.write(content)
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/api/chat":
                return self._json(200, AGENT.answer(self._principal(), str(body.get("message", ""))).public())
            if self.path == "/api/confirm":
                return self._json(200, AGENT.escalations.confirm(self._principal(), str(body.get("action_id", ""))))
            self._json(404, {"error": "Unknown endpoint"})
        except AuthorizationError as exc:
            self._json(403, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except Exception:
            self._json(500, {"error": "Unexpected server error. Check local logs."})


def main() -> None:
    print("ParcelPilot support agent on http://localhost:8000")
    ThreadingHTTPServer(("", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
