"""Frozen system 7 acceptance tests R1-R5, DESIGN.md section "System 7 acceptance tests R1-R5
(FROZEN before the system 7 build)", lines 622-658 at DESIGN.md d1080e3 (section sha256
441ab4213c89001c2a4796590eb09083bc30c46285f47a690982868e8d347733, frozen by Q at 2082bce
and unchanged since; at Q's docs commit 0d53a77 the section sits at lines 634-670 with the
same hash; at 54f6d61 they sit at lines 634-670). Section 5.4a notes at the same base (lines
659-664, sha256 19998978...). Written by Kimi K3 from Q's frozen text. Any change to this file
after its sha256 is posted is a logged FINDING.
FINDING S7-1 (Q, 28 Dec 20:07 UTC, before any system 7 implementation commit): the first
version (sha256 aa06007e...) had two defects in R3 only. (a) line 228 stored the returned
payload dict where the report file path was meant, so line 240 raised AttributeError for any
implementation. (b) line 248 asserted next from_seq == previous to_seq, contradicting the
frozen rule (from_seq is the seq of the previous review.closed, which is appended after the
previous tip, so from_seq == previous to_seq + 1) and the test's own line 246. R1, R2, R4 and
R5 were unchanged. Amended lines: 228, 240, 248. No implementation existed when this was made.
FINDING S7-1b (Q, 28 Dec 20:22 UTC, same file, still before any implementation): the
docstring convention line for R3 repeated the same wrong wording ("next from_seq == previous
to_seq"); it now reads "next from_seq == previous to_seq + 1", matching the frozen DESIGN
text (from_seq equals the seq of the previous review.closed). The frozen DESIGN section is
unchanged; the clarification is recorded in DESIGN section 5.4a notes.

Conventions the frozen text leaves to the test file, disclosed to the group before the
first run:
  - review is run as a subprocess of core/lequtis.py (`review`) with sys.executable and
    LEQUTIS_STATE; stdout must parse as exactly one JSON object, stderr must carry no
    Traceback, exit code 0. State is built in-process, the review command runs as a
    subprocess.
  - R2: the amber goal is a test-only `amber:` action registered in ACTIONS as the frozen
    system 4, 5 and 8a files do. The parked goal is a `remember:` goal whose verification
    is forced to reject (mock.patch.object(lequtis, "_verify", ...) as tests/test_system3.py
    does) three times, which is MAX_ATTEMPTS.
  - R2: `counts` is compared as event type -> count over the range (from_seq, to_seq], i.e.
    seq strictly greater than from_seq up to and including to_seq; from_seq is 0 when no
    review.closed exists, so the first review covers every event. The review.closed event it
    appends is not in its own range.
  - R3: `from_seq` equals the seq of the previous review.closed (read from the events
    table), to_seq strictly greater, ranges half-open (from_seq, to_seq] and contiguous:
    next from_seq == previous to_seq + 1 (the marker sits right after the previous tip),
    no gap and no overlap. `counts` summed equals `events`.
  - R4: full dump = every row, every column of agenda, tasks, executions and memory,
    ordered by id. Only new event is review.closed (no outbox exists yet, so no
    outbox.gap is due).
  - R5: nested full-suite run skipped inside a child run (LEQUTIS_S7_CHILD, as M11, G10
    and S5 do); the clean-tree scan uses the G12 patterns, skipping DESIGN.md, the other
    frozen files that name machine paths, and itself.
Red first: on the system 8a tip (103b71a) this file fails or errors before any system 7
implementation commit exists."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
FORCED_REJECT = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}


def _register(name, risk):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    lequtis.ACTION_RISK[name] = risk


def _utc_date():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class FrozenSystem7Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        self._saved = dict(lequtis.ACTIONS)
        self._saved_risk = dict(lequtis.ACTION_RISK)
        _register("amber", "amber")
        lequtis.init()

    def tearDown(self):
        lequtis.ACTIONS.clear()
        lequtis.ACTIONS.update(self._saved)
        lequtis.ACTION_RISK.clear()
        lequtis.ACTION_RISK.update(self._saved_risk)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ["LEQUTIS_STATE"] = str(self.state)

    # ---- helpers -------------------------------------------------------------
    def _review(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_APPROVALS", "LEQUTIS_M11_CHILD", "LEQUTIS_G10_CHILD", "LEQUTIS_S8A_CHILD", "LEQUTIS_S7_CHILD")}
        env["LEQUTIS_STATE"] = str(self.state)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "review"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        self.assertEqual(p.returncode, 0, (p.stdout[-500:], p.stderr[-500:]))
        try:
            payload = json.loads(p.stdout)
        except ValueError:
            self.fail("stdout is not one JSON object: %r (stderr %r)" % (p.stdout[:400], p.stderr[:400]))
        self.assertIsInstance(payload, dict)
        return payload

    def _rows(self, sql, args=()):
        with lequtis.connect() as db:
            return [tuple(r) for r in db.execute(sql, args).fetchall()]

    def _events(self, etype=None):
        rows = self._rows("SELECT seq, event_type, payload FROM events ORDER BY seq")
        if etype is None:
            return rows
        return [(s, json.loads(p)) for s, t, p in rows if t == etype]

    def _report_files(self):
        rd = self.state / "reviews"
        return sorted(rd.iterdir()) if rd.is_dir() else []

    def _range_counts(self, from_seq, to_seq):
        c = Counter()
        for s, t, _ in self._events():
            if from_seq < s <= to_seq:
                c[t] += 1
        return c

    def _check_report(self, payload, expected_from=None, expected_to=None):
        """Common R1/R2/R3 checks on the returned JSON and the report file."""
        today = _utc_date()
        rd = self.state / "reviews"
        self.assertTrue(rd.is_dir(), "no reviews directory in the state dir")
        names = [p.name for p in self._report_files()]
        first = "%s.json" % today
        self.assertIn(first, names)
        for key in ("from_seq", "to_seq", "events", "counts", "items"):
            self.assertIn(key, payload, key)
        rep_file = rd / first
        self.assertEqual(rep_file.stat().st_mode & 0o777, 0o600)
        # the report on disk is the one the returned payload describes
        on_disk = json.loads(rep_file.read_text())
        for key in ("from_seq", "to_seq", "events", "counts", "items"):
            self.assertEqual(on_disk.get(key), payload[key], key)
        if expected_from is not None:
            self.assertEqual(payload["from_seq"], expected_from)
        if expected_to is not None:
            self.assertEqual(payload["to_seq"], expected_to)
        self.assertEqual(payload["events"], payload["to_seq"] - payload["from_seq"])
        actual = self._range_counts(payload["from_seq"], payload["to_seq"])
        got = {k: v for k, v in payload["counts"].items() if v}
        self.assertEqual(got, dict(actual))
        self.assertEqual(sum(payload["counts"].values()), payload["events"])
        closed = self._events("review.closed")
        self.assertTrue(closed)
        last_seq, last = closed[-1]
        self.assertEqual(last_seq, payload["to_seq"] + 1)
        self.assertEqual(last, {"from_seq": payload["from_seq"], "to_seq": payload["to_seq"],
                                "events": payload["events"],
                                "report_sha256": hashlib.sha256(rep_file.read_bytes()).hexdigest()})
        return on_disk

    # ---- R1 ------------------------------------------------------------------
    def test_r1_empty_history(self):
        before = len(self._events())
        payload = self._review()
        self.assertEqual(before, 0)
        self._check_report(payload, expected_from=0, expected_to=before)
        self.assertEqual(payload["items"], [])
        closed = self._events("review.closed")
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0][1]["report_sha256"],
                         hashlib.sha256((self.state / "reviews" / ("%s.json" % _utc_date())).read_bytes()).hexdigest())
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- R2 ------------------------------------------------------------------
    def test_r2_mixed_history(self):
        g_green = lequtis.add_goal("remember: r2 green")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        self.assertEqual(r["agenda_id"], g_green["id"])
        g_park = lequtis.add_goal("remember: r2 forced reject")
        with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
            for _ in range(lequtis.MAX_ATTEMPTS):
                self.assertEqual(lequtis.run_once()["status"], "failed")
        g_amber = lequtis.add_goal("amber: r2 wait for a human")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval", r)
        with lequtis.connect() as db:
            st = {row["id"]: row["status"] for row in db.execute("SELECT id, status FROM agenda").fetchall()}
        self.assertEqual(st[g_park["id"]], "parked")
        self.assertEqual(st[g_amber["id"]], "awaiting_approval")
        self.assertTrue(lequtis.verify_chain()["ok"])
        tip = self._events()[-1][0]
        p1 = self._review()
        self._check_report(p1, expected_from=0, expected_to=tip)
        kinds = sorted((it.get("kind"), it.get("agenda_id")) for it in p1["items"])
        self.assertEqual(kinds, sorted([("parked", g_park["id"]), ("awaiting_approval", g_amber["id"])]))
        first_file = self.state / "reviews" / ("%s.json" % _utc_date())
        first_bytes = first_file.read_bytes()
        closed_before = len(self._events("review.closed"))
        p2 = self._review()
        today = _utc_date()
        second_file = self.state / "reviews" / ("%s-2.json" % today)
        self.assertTrue(second_file.is_file(), sorted(x.name for x in self._report_files()))
        self.assertEqual(first_file.read_bytes(), first_bytes)
        self.assertEqual(second_file.stat().st_mode & 0o777, 0o600)
        on_disk2 = json.loads(second_file.read_text())
        for key in ("from_seq", "to_seq", "events", "counts", "items"):
            self.assertEqual(on_disk2.get(key), p2[key], key)
        closed = self._events("review.closed")
        self.assertEqual(len(closed), closed_before + 1)
        self.assertEqual(closed[-2][1]["report_sha256"], hashlib.sha256(first_bytes).hexdigest())
        self.assertEqual(closed[-1][1]["report_sha256"], hashlib.sha256(second_file.read_bytes()).hexdigest())
        self.assertNotEqual(closed[-2][1]["report_sha256"], closed[-1][1]["report_sha256"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- R3 ------------------------------------------------------------------
    def test_r3_incremental(self):
        payloads = []
        files = []
        for title in ("remember: r3 A", "log: r3 B", "note todo: r3 C"):
            g = lequtis.add_goal(title)
            r = lequtis.run_once()
            self.assertEqual(r["status"], "succeeded", (title, r))
            self.assertEqual(r["agenda_id"], g["id"])
            tip = self._events()[-1][0]
            p = self._review()
            payloads.append(p)
            files.append(self.state / "reviews" / ("%s.json" % _utc_date() if not payloads[:-1] else "%s-%d.json" % (_utc_date(), len(payloads))))
        today = _utc_date()
        names = sorted(x.name for x in self._report_files())
        self.assertEqual(names, ["%s-2.json" % today, "%s-3.json" % today, "%s.json" % today])
        closed = self._events("review.closed")
        self.assertEqual(len(closed), 3)
        self.assertEqual(payloads[0]["from_seq"], 0)
        for i, p in enumerate(payloads):
            self.assertEqual(closed[i][0], p["to_seq"] + 1)
            self.assertEqual(closed[i][1]["from_seq"], p["from_seq"])
            self.assertEqual(closed[i][1]["to_seq"], p["to_seq"])
            self.assertEqual(closed[i][1]["events"], p["events"])
            self.assertEqual(closed[i][1]["report_sha256"], hashlib.sha256(files[i].read_bytes()).hexdigest())
            self.assertEqual(sum(p["counts"].values()), p["events"])
            self.assertEqual(p["events"], p["to_seq"] - p["from_seq"])
            got = {k: v for k, v in p["counts"].items() if v}
            self.assertEqual(got, dict(self._range_counts(p["from_seq"], p["to_seq"])))
        for i in range(1, 3):
            self.assertEqual(payloads[i]["from_seq"], closed[i - 1][0])
            self.assertGreater(payloads[i]["to_seq"], payloads[i - 1]["to_seq"])
            self.assertEqual(payloads[i]["from_seq"], payloads[i - 1]["to_seq"] + 1)
        self.assertEqual(payloads[2]["to_seq"] + 1, closed[2][0])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- R4 ------------------------------------------------------------------
    def test_r4_read_only(self):
        g = lequtis.add_goal("remember: r4 green")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        lequtis.add_goal("amber: r4 waiting")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        dump_sql = {"agenda": "SELECT * FROM agenda ORDER BY id",
                    "tasks": "SELECT * FROM tasks ORDER BY id",
                    "executions": "SELECT * FROM executions ORDER BY id",
                    "memory": "SELECT * FROM memory ORDER BY id"}
        before = {t: self._rows(q) for t, q in dump_sql.items()}
        ev_before = self._events()
        p = self._review()
        after = {t: self._rows(q) for t, q in dump_sql.items()}
        self.assertEqual(after, before)
        ev_after = self._events()
        self.assertEqual(ev_after[:len(ev_before)], ev_before)
        new = [t for _, t, _ in ev_after[len(ev_before):]]
        self.assertEqual(new, ["review.closed"])
        self.assertEqual(p["to_seq"], ev_before[-1][0])
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- R5 ------------------------------------------------------------------
    def test_r5_full_suite_green_and_tree_clean(self):
        if os.environ.get("LEQUTIS_S7_CHILD") or os.environ.get("LEQUTIS_G10_CHILD") or os.environ.get("LEQUTIS_M11_CHILD") or os.environ.get("LEQUTIS_S8A_CHILD"):
            self.skipTest("child run of the full suite")
        self.assertTrue((ROOT / "tests").is_dir() and any((ROOT / "tests").glob("test_*.py")))
        self.assertTrue((ROOT / "docs").is_dir() and any((ROOT / "docs").glob("*.md")))
        allowed = {ROOT / "DESIGN.md", ROOT / "tests" / "test_system4_followup_frozen.py",
                   ROOT / "tests" / "test_system5_frozen.py", ROOT / "tests" / "test_system6_frozen.py",
                   ROOT / "tests" / "test_system8a_frozen.py", Path(__file__).resolve()}
        path_re = re.compile(r"/(?:workspace|home|Users|root|mnt)/")
        secret_re = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
                               r"xox[baprs]-|password\s*=\s*\S|api[_-]?key\s*[:=]\s*\S|secret\s*[:=]\s*\S|"
                               r"token\s*[:=]\s*\S|Bearer [A-Za-z0-9._-]{20,}")
        bad = []
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if not path.is_file() or any(part in (".git", "__pycache__", "dist") for part in rel.parts) or path.suffix == ".pyc":
                continue
            if path.resolve() in allowed:
                continue
            text = path.read_text(errors="replace")
            if path_re.search(text):
                bad.append("machine path in %s" % rel)
            if secret_re.search(text):
                bad.append("possible secret in %s" % rel)
        self.assertEqual(bad, [])
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_STATE", "LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE",
                            "LEQUTIS_G10_CHILD", "LEQUTIS_M11_CHILD", "LEQUTIS_S8A_CHILD")}
        env["LEQUTIS_S7_CHILD"] = "1"
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=1200)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-4000:])


if __name__ == "__main__":
    unittest.main()
