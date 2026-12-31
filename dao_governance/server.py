import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .config import Config
from .errors import DaoError, ValidationError
from .service import DaoService
from .store import JsonStore

log = logging.getLogger("dao_governance.server")
WEB = Path(__file__).parent / "web" / "index.html"


def _reject_constant(value):
    raise ValidationError(f"non-finite JSON number {value!r} rejected")


def make_handler(svc, config):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DaoGovernance/1.0"

        def log_message(self, fmt, *args):
            log.info("%s - %s", self.address_string(), fmt % args)

        def _send(self, code, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "frame-ancestors 'none'")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValidationError("invalid Content-Length")
            if n < 0 or n > config.max_body_bytes:
                raise ValidationError("request body too large")
            if n == 0:
                return {}
            try:
                return json.loads(self.rfile.read(n),
                                  parse_constant=_reject_constant)
            except ValidationError:
                raise
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ValidationError("body must be valid JSON")

        def _object_body(self):
            data = self._body()
            if not isinstance(data, dict):
                raise ValidationError("request body must be a JSON object")
            return data

        def do_GET(self):
            u = urlparse(self.path)
            path = u.path.rstrip("/") or "/"
            q = parse_qs(u.query)
            parts = [unquote(x) for x in path.split("/")]
            try:
                if path == "/":
                    return self._send(200, WEB.read_bytes(),
                                      "text/html; charset=utf-8")
                if path == "/health":
                    return self._send(200, {"status": "ok",
                                            **svc.analytics()})
                if path == "/api/analytics":
                    return self._send(200, svc.analytics())
                if path == "/api/treasury":
                    return self._send(200, svc.treasury())
                if path == "/api/parameters":
                    return self._send(200, svc.parameters)
                if path == "/api/members":
                    return self._send(200, svc.list_members())
                if path == "/api/proposals":
                    return self._send(200, svc.list_proposals(
                        q.get("status", [None])[0]))
                if len(parts) == 4 and parts[1:3] == ["api", "members"]:
                    return self._send(200, svc.get_member(parts[3]))
                if len(parts) == 4 and parts[1:3] == ["api", "proposals"]:
                    return self._send(200, svc.get_proposal(parts[3]))
                return self._send(404, {"error": "not found", "path": path})
            except DaoError as e:
                return self._send(e.status, {"error": str(e)})
            except Exception:
                log.exception("unhandled")
                return self._send(500, {"error": "internal error"})

        def do_POST(self):
            path = urlparse(self.path).path.rstrip("/") or "/"
            parts = [unquote(x) for x in path.split("/")]
            try:
                data = self._object_body()
                if path == "/api/members":
                    return self._send(201, svc.create_member(data))
                if path == "/api/proposals":
                    return self._send(201, svc.create_proposal(data))
                if path == "/api/treasury/deposit":
                    return self._send(200, svc.deposit_treasury(data))
                if len(parts) == 5 and parts[1:3] == ["api", "members"]:
                    if parts[4] == "delegate":
                        return self._send(200, svc.delegate(parts[3], data))
                    if parts[4] == "transfer":
                        return self._send(200, svc.transfer(parts[3], data))
                if len(parts) == 5 and parts[1:3] == ["api", "proposals"]:
                    action = parts[4]
                    if action == "vote":
                        return self._send(200, svc.vote(parts[3], data))
                    if action == "finalize":
                        return self._send(200, svc.finalize(parts[3]))
                    if action == "queue":
                        return self._send(200, svc.queue(parts[3]))
                    if action == "execute":
                        return self._send(200, svc.execute(parts[3]))
                    if action == "cancel":
                        return self._send(200, svc.cancel(parts[3], data))
                return self._send(404, {"error": "not found", "path": path})
            except DaoError as e:
                return self._send(e.status, {"error": str(e)})
            except Exception:
                log.exception("unhandled")
                return self._send(500, {"error": "internal error"})

    return Handler


def serve(config=None, seed=False):
    config = config or Config.from_env()
    svc = DaoService(JsonStore(config.data_path), config)
    if seed:
        from .demo_data import seed_demo
        print("Demo seed:", json.dumps(seed_demo(svc)["analytics"]))
    httpd = ThreadingHTTPServer((config.host, config.port),
                                make_handler(svc, config))
    print(f"DAO governance platform on http://{config.host}:{config.port}"
          "  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
