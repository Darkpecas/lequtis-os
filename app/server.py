"""Read-only HTTP server for the LeQutis phone app (stdlib only)."""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from app import store
from app.auth import Auth

ROOT = Path(__file__).resolve().parents[1]
WILDCARDS = {"0.0.0.0", "::", ""}
MAX_BODY = 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'",
    "Referrer-Policy": "no-referrer",
}
mimetypes.add_type("application/manifest+json", ".webmanifest")


def make_server(
    host: str,
    port: int,
    db_path: Path,
    gates_path: Path,
    pin_file: Path,
    static_dir: Path,
    allow_any: bool = False,
) -> ThreadingHTTPServer:
    if host in WILDCARDS and not allow_any:
        raise ValueError("refusing to bind to all interfaces; pass --allow-any to override")
    auth = Auth(Path(pin_file))  # FileNotFoundError when no PIN has been set
    static_root = Path(static_dir).resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "LeQutisApp"

        def log_message(self, fmt, *args):  # no request logging (paths can hold queries)
            pass

        # -- helpers ---------------------------------------------------
        def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json",
                       {"Cache-Control": "no-store"})

        def _authed(self) -> bool:
            header = self.headers.get("Authorization", "")
            token = header[7:] if header.startswith("Bearer ") else ""
            return bool(token) and auth.check(token, time.time())

        # -- routes ----------------------------------------------------
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path.startswith("/api/"):
                return self._api_get(url)
            return self._static(url.path)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/login":
                return self._json(404, {"error": "not_found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(length))
                pin = body["pin"]
                if not isinstance(pin, str):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": "bad_request"})
            client = self.client_address[0]
            now = time.time()
            if auth.is_locked(client, now):
                return self._json(429, {"error": "locked"})
            token = auth.login(pin, client, now)
            if token is None:
                return self._json(401, {"error": "bad_pin"})
            return self._json(200, {"token": token})

        def _method_not_allowed(self):
            self._json(405, {"error": "read_only"})

        do_PUT = do_DELETE = do_PATCH = _method_not_allowed

        def _api_get(self, url):
            if not self._authed():
                return self._json(401, {"error": "unauthorised"})
            query = parse_qs(url.query)
            try:
                with store.snapshot(db_path) as conn:
                    if url.path == "/api/today":
                        return self._json(200, store.today(conn, gates_path))
                    if url.path == "/api/memory":
                        q = (query.get("q") or [""])[0]
                        return self._json(200, {"results": store.memory_search(conn, q)})
                    if url.path == "/api/evidence":
                        return self._json(200, store.evidence(conn))
                    if url.path == "/api/status":
                        return self._json(200, store.status(conn))
            except (sqlite3.Error, OSError):
                # torn copy, corrupt or vanished DB: answer, never drop the connection
                return self._json(503, {"error": "state_unavailable"})
            return self._json(404, {"error": "not_found"})

        def _static(self, raw_path: str):
            rel = unquote(raw_path)
            if rel.startswith("/static/"):
                rel = rel[len("/static/"):]
            rel = rel.lstrip("/") or "index.html"
            target = (static_root / rel).resolve()
            if not target.is_relative_to(static_root) or not target.is_file():
                return self._json(404, {"error": "not_found"})
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            cache = "no-cache" if target.name in {"sw.js", "index.html"} else "max-age=3600"
            return self._send(200, target.read_bytes(), ctype, {"Cache-Control": cache})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def default_db() -> Path:
    state = Path(os.environ.get("LEQUTIS_STATE", ROOT / "state"))
    return Path(os.environ.get("LEQUTIS_DB", state / "lequtis.db")).expanduser()


def default_pin_file() -> Path:
    return Path(os.environ.get("LEQUTIS_APP_PIN_FILE", "~/.lequtis-app/pin")).expanduser()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="LeQutis phone app (read-only)")
    ap.add_argument("--host", default=os.environ.get("LEQUTIS_APP_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("LEQUTIS_APP_PORT", "8787")))
    ap.add_argument("--allow-any", action="store_true", help="allow binding all interfaces")
    args = ap.parse_args(argv)
    try:
        srv = make_server(
            args.host, args.port, default_db(),
            ROOT / "knowledge" / "LIVE_LOOP_GATES.json",
            default_pin_file(), Path(__file__).parent / "static", args.allow_any,
        )
    except FileNotFoundError:
        print("no PIN set: run `python3 -m app.set_pin` first")
        return 2
    except ValueError as exc:
        print(str(exc))
        return 2
    print(f"LeQutis app on http://{args.host}:{srv.server_address[1]} (read-only)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
