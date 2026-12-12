"""HTTP API built only on the Python 3.11 standard library.

Routes::

    GET  /healthz
    GET  /status
    GET  /audit
    GET  /snapshot/<snapshot_id>
    POST /op                     {"action": "...", "data": {...}}
    POST /op/<action>            {...}

Errors map domain exceptions to stable HTTP status codes; no exception
text ever escapes as a stack trace.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from fillguard.errors import (
    FillGuardError,
    IntegrityError,
    StateConflictError,
    ValidationError,
)
from fillguard.workbench import Workbench

STATUS_FOR_ERROR = {
    ValidationError: 400,
    StateConflictError: 409,
    IntegrityError: 409,
    FillGuardError: 500,
}


def build_server(workbench: Workbench, host: str = "127.0.0.1",
                 port: int = 8080) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "FillGuard/1.0"

        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body, sort_keys=True).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValidationError(f"invalid JSON body: {exc}")
            if not isinstance(parsed, dict):
                raise ValidationError("JSON body must be an object")
            return parsed

        def log_message(self, fmt, *args):  # quiet by default
            return

        def do_GET(self):
            path = urlparse(self.path).path.rstrip("/") or "/"
            try:
                if path == "/healthz":
                    return self._send(200, {"status": "ok"})
                if path == "/status":
                    return self._send(200, workbench.status())
                if path == "/audit":
                    return self._send(200, workbench.audit())
                if path.startswith("/snapshot/"):
                    snapshot_id = path[len("/snapshot/"):]
                    return self._send(
                        200, workbench.get_snapshot({"snapshot_id": snapshot_id})
                    )
                return self._send(404, {"error": "not found", "path": path})
            except FillGuardError as exc:
                self._send_error(exc)

        def do_POST(self):
            path = urlparse(self.path).path.rstrip("/")
            try:
                body = self._read_json()
                if path == "/op":
                    action = body.get("action")
                    if not action:
                        raise ValidationError("missing 'action' field")
                    data = body.get("data", {})
                elif path.startswith("/op/"):
                    action = path[len("/op/"):]
                    data = body
                else:
                    return self._send(404, {"error": "not found", "path": path})
                return self._send(200, workbench.execute(action, data))
            except FillGuardError as exc:
                self._send_error(exc)

        def _send_error(self, exc: FillGuardError) -> None:
            code = 500
            for error_type, status in STATUS_FOR_ERROR.items():
                if isinstance(exc, error_type):
                    code = status
                    break
            self._send(code, {"error": type(exc).__name__, "detail": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)


def serve(db, host: str = "127.0.0.1", port: int = 8080) -> None:
    workbench = Workbench(db)
    httpd = build_server(workbench, host, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        workbench.close()
