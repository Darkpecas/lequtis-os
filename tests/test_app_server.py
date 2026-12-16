import hashlib
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from tests.app_helpers import KernelFixture, ROOT

from app.auth import set_pin
from app.server import make_server

GATES = ROOT / "knowledge" / "LIVE_LOOP_GATES.json"
STATIC = ROOT / "app" / "static"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class ServerCase(unittest.TestCase):
    init_db = True

    def setUp(self):
        self.k = KernelFixture()
        self.addCleanup(self.k.cleanup)
        if self.init_db:
            self.k.init()
        self.pin_file = self.k.dir / "pin"
        set_pin(self.pin_file, "123456")
        self.srv = make_server("127.0.0.1", 0, self.k.db, GATES, self.pin_file, STATIC)
        self.port = self.srv.server_address[1]
        t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, body=None, token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        c.request(method, path, data, headers)
        r = c.getresponse()
        raw = r.read()
        hdrs = dict(r.getheaders())
        c.close()
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw
        return r.status, parsed, hdrs

    def login(self):
        s, b, _ = self.req("POST", "/api/login", {"pin": "123456"})
        self.assertEqual(s, 200)
        return b["token"]


class ServerTests(ServerCase):
    def test_api_requires_token(self):
        for p in ("/api/today", "/api/memory?q=a", "/api/evidence", "/api/status"):
            self.assertEqual(self.req("GET", p)[0], 401, p)
        self.assertEqual(self.req("GET", "/api/today", token="bogus")[0], 401)

    def test_login_then_today_ok(self):
        tok = self.login()
        s, b, h = self.req("GET", "/api/today", token=tok)
        self.assertEqual(s, 200)
        self.assertIn("agenda", b)
        self.assertEqual(h.get("Cache-Control"), "no-store")
        self.assertEqual(h.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("default-src 'self'", h.get("Content-Security-Policy", ""))

    def test_wrong_pin_401_then_429_after_five(self):
        for _ in range(5):
            self.assertEqual(self.req("POST", "/api/login", {"pin": "000000"})[0], 401)
        self.assertEqual(self.req("POST", "/api/login", {"pin": "123456"})[0], 429)

    def test_bad_login_body_is_400_not_500(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST", "/api/login", "not json", {"Content-Type": "application/json"})
        self.assertEqual(c.getresponse().status, 400)

    def test_memory_query_literal_percent(self):
        self.k.cli("remember", "margin is 100% of cost")
        tok = self.login()
        s, b, _ = self.req("GET", "/api/memory?q=100%25", token=tok)
        self.assertEqual((s, len(b["results"])), (200, 1))
        s, b, _ = self.req("GET", "/api/memory?q=1%25", token=tok)
        self.assertEqual(b["results"], [])

    def test_missing_q_returns_empty_list(self):
        tok = self.login()
        s, b, _ = self.req("GET", "/api/memory", token=tok)
        self.assertEqual((s, b["results"]), (200, []))

    def test_long_memory_truncated_to_2000_chars(self):
        self.k.cli("remember", "q" * 5000)
        tok = self.login()
        s, b, _ = self.req("GET", "/api/memory?q=qqq", token=tok)
        self.assertLessEqual(len(b["results"][0]["content"]), 2000)

    def test_evidence_and_status_shapes(self):
        tok = self.login()
        s, b, _ = self.req("GET", "/api/evidence", token=tok)
        self.assertTrue(b["chain"]["ok"])
        s, b, _ = self.req("GET", "/api/status", token=tok)
        self.assertTrue(b["initialised"])

    def test_static_index_served_without_token(self):
        s, b, _ = self.req("GET", "/")
        self.assertEqual(s, 200)

    def test_static_traversal_is_404(self):
        for p in ("/static/../../etc/passwd", "/static/%2e%2e/%2e%2e/etc/passwd",
                  "/static/..%2f..%2fetc/passwd", "/../etc/passwd"):
            self.assertIn(self.req("GET", p)[0], (400, 404), p)

    def test_unknown_api_path_404_and_write_methods_rejected(self):
        tok = self.login()
        self.assertEqual(self.req("GET", "/api/nope", token=tok)[0], 404)
        self.assertEqual(self.req("PUT", "/api/today", {"a": 1}, token=tok)[0], 405)
        self.assertEqual(self.req("DELETE", "/api/today", token=tok)[0], 405)

    def test_unreadable_db_returns_503_json_not_a_dropped_connection(self):
        tok = self.login()
        self.k.db.write_bytes(b"this is not a sqlite database" * 50)
        for p in ("/api/today", "/api/memory?q=a", "/api/evidence", "/api/status"):
            s, b, _ = self.req("GET", p, token=tok)
            self.assertEqual((s, b["error"]), (503, "state_unavailable"), p)

    def test_readonly_db_unchanged_after_requests(self):
        before = sha(self.k.db)
        tok = self.login()
        for p in ("/api/today", "/api/memory?q=a", "/api/evidence", "/api/status"):
            self.req("GET", p, token=tok)
        self.assertEqual(sha(self.k.db), before)


class UninitialisedTests(ServerCase):
    init_db = False

    def test_uninitialised_db_endpoints_200_empty(self):
        tok = self.login()
        s, b, _ = self.req("GET", "/api/today", token=tok)
        self.assertEqual((s, b["agenda"]), (200, []))
        s, b, _ = self.req("GET", "/api/status", token=tok)
        self.assertEqual((s, b["initialised"]), (200, False))
        s, b, _ = self.req("GET", "/api/evidence", token=tok)
        self.assertEqual((s, b["events"]), (200, []))


class StartupTests(unittest.TestCase):
    def test_refuses_wildcard_bind_without_flag(self):
        with tempfile.TemporaryDirectory() as d:
            pin = Path(d) / "pin"
            set_pin(pin, "123456")
            for host in ("0.0.0.0", "::"):
                with self.assertRaises(ValueError):
                    make_server(host, 0, Path(d) / "x.db", GATES, pin, STATIC)

    def test_server_refuses_to_start_without_pin_file(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                make_server("127.0.0.1", 0, Path(d) / "x.db", GATES, Path(d) / "nopin", STATIC)


if __name__ == "__main__":
    unittest.main()
