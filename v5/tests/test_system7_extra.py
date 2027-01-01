"""System 7 extra tests (non-frozen). Written by Q on 28 Dec 2026 after the system 7 build
(84cb8a6) was accepted, from Oracle's four probes and CoS's DESIGN 5.4a privacy check, plus
the concurrency defect FINDING S7-3 (fixed in r2). Not frozen: these pin behaviour the frozen
R1-R5 leave implicit.

  E1 a signed state reviewed WITH the anchor key keeps its mac and verifies
     (anchor_authenticated true).
  E2 a second review on an unchanged state covers zero events, counts {}, and writes the
     next report name (-2.json).
  E3 an expired, unconsumed chained approval is listed as approval_expired_unconsumed
     {approval_id, agenda_id}; a lagging anchor is listed as anchor_lag
     {anchor_events, events} and the review resynchronises it.
  E4 report-name collisions: a directory and a dangling symlink at today's names are
     skipped; the report lands at the next free name, 0600, O_EXCL.
  E5 privacy (DESIGN 5.4a): the report and review stdout never carry memory content or a
     goal's text; only ids, kinds and counts.
  E6 concurrency (FINDING S7-3): eight reviews launched together never double-count; their
     ranges are disjoint and contiguous, exactly one carries the events, and every
     review.closed report_sha256 matches a distinct report file on disk.
Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402
APPROVER = "uid:4242:approver"
CHILD_VARS = ("LEQUTIS_M11_CHILD", "LEQUTIS_G10_CHILD", "LEQUTIS_S8A_CHILD", "LEQUTIS_S7_CHILD", "LEQUTIS_S8B_CHILD")


def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class System7ExtraTests(unittest.TestCase):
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
    def _env(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_APPROVALS",) + CHILD_VARS}
        env["LEQUTIS_STATE"] = str(self.state)
        return env

    def _review(self):
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "review"],
                           cwd=str(ROOT), env=self._env(), capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        self.assertEqual(p.returncode, 0, (p.stdout[-500:], p.stderr[-500:]))
        return json.loads(p.stdout)

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT seq, event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["seq"], r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[1] == etype]

    def _report_files(self):
        rd = self.state / "reviews"
        return sorted(p for p in rd.iterdir()) if rd.is_dir() else []

    # ---- E1 ------------------------------------------------------------------
    def test_e1_review_with_key_keeps_the_signed_anchor(self):
        key = self.root / "anchor.key"
        key.write_bytes(os.urandom(32).hex().encode())
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(key)
        lequtis.add_goal("remember: signed goal")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v["anchor_authenticated"], True, v)
        rep = self._review()
        self.assertIn("from_seq", rep)
        anchor = json.loads((self.state / "anchor.json").read_text())
        self.assertIn("mac", anchor)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v["anchor_authenticated"], True, v)
        self.assertEqual(v["events"], rep["to_seq"] + 1)

    # ---- E2 ------------------------------------------------------------------
    def test_e2_second_review_covers_zero_events_and_uses_the_next_name(self):
        lequtis.add_goal("remember: one")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        first = self._review()
        self.assertGreater(first["events"], 0)
        second = self._review()
        self.assertEqual(second["events"], 0)
        self.assertEqual(second["counts"], {})
        self.assertEqual(second["from_seq"], first["review_closed_seq"])
        self.assertEqual(second["to_seq"], first["review_closed_seq"])
        self.assertEqual(second["items"], [])
        self.assertTrue(second["report"].endswith("-2.json"), second["report"])
        files = [p.name for p in self._report_files()]
        self.assertEqual(files, ["%s-2.json" % _today(), "%s.json" % _today()])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- E3 ------------------------------------------------------------------
    def test_e3_expired_unconsumed_approval_is_listed(self):
        lequtis.ACTIONS["amber"] = {"parse": lambda t: {"text": t[7:].strip()} if t.startswith("amber: ") and t[7:].strip() else None,
                                    "act": lequtis._act_remember, "accept": lequtis._accept_remember}
        lequtis.ACTION_RISK["amber"] = "amber"
        try:
            g = lequtis.add_goal("amber: wait for a human")
            self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
            ap = operator_tool.record_approval(g["id"], "approved for the test", principal=APPROVER, by="alan-test", hours=0.0001)
            time.sleep(1.1)
            rep = self._review()
        finally:
            lequtis.ACTIONS.pop("amber", None)
            lequtis.ACTION_RISK.pop("amber", None)
        expired = [it for it in rep["items"] if it.get("kind") == "approval_expired_unconsumed"]
        self.assertEqual(expired, [{"kind": "approval_expired_unconsumed", "approval_id": ap["approval_id"], "agenda_id": g["id"]}], rep["items"])
        # a consumed approval is never listed
        lequtis.ACTIONS["amber"] = {"parse": lambda t: {"text": t[7:].strip()} if t.startswith("amber: ") and t[7:].strip() else None,
                                    "act": lequtis._act_remember, "accept": lequtis._accept_remember}
        lequtis.ACTION_RISK["amber"] = "amber"
        try:
            g2 = lequtis.add_goal("amber: second wait")
            self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
            ap2 = operator_tool.record_approval(g2["id"], "approved for the test", principal=APPROVER, by="alan-test")
            self.assertEqual(lequtis.run_once()["status"], "succeeded")
        finally:
            lequtis.ACTIONS.pop("amber", None)
            lequtis.ACTION_RISK.pop("amber", None)
        rep2 = self._review()
        listed = {it.get("approval_id") for it in rep2["items"] if it.get("kind") == "approval_expired_unconsumed"}
        self.assertNotIn(ap2["approval_id"], listed)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_e3_anchor_lag_is_listed_and_review_resynchronises(self):
        lequtis.add_goal("remember: one")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            rows = db.execute("SELECT seq, event_hash FROM events ORDER BY seq").fetchall()
        n = len(rows) - 1
        (self.state / "anchor.json").write_text(json.dumps({"events": n, "tip": rows[n - 1]["event_hash"]}, sort_keys=True) + "\n")
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v["reason"], "anchor_behind", v)
        rep = self._review()
        lag = [it for it in rep["items"] if it.get("kind") == "anchor_lag"]
        self.assertEqual(len(lag), 1, rep["items"])
        self.assertEqual(lag[0]["anchor_events"], n)
        self.assertEqual(lag[0]["events"], rep["to_seq"])
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["events"], rep["to_seq"] + 1)

    # ---- E4 ------------------------------------------------------------------
    def test_e4_report_name_collisions_are_skipped(self):
        lequtis.add_goal("remember: one")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        rd = self.state / "reviews"
        rd.mkdir(parents=True, exist_ok=True)
        os.chmod(rd, 0o700)
        (rd / ("%s.json" % _today())).mkdir()                       # a directory in the way
        os.symlink(str(self.root / "nowhere"), rd / ("%s-2.json" % _today()))  # dangling symlink
        rep = self._review()
        self.assertTrue(rep["report"].endswith("-3.json"), rep["report"])
        self.assertTrue((rd / ("%s-3.json" % _today())).is_file())
        self.assertTrue((rd / ("%s.json" % _today())).is_dir())
        self.assertTrue((rd / ("%s-2.json" % _today())).is_symlink())
        self.assertEqual((rd / ("%s-3.json" % _today())).stat().st_mode & 0o777, 0o600)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- E5 ------------------------------------------------------------------
    def test_e5_report_never_carries_goal_text_or_memory_content(self):
        marker = "ZEBRA-QUARTZ-7731"
        lequtis.add_goal("remember: %s remembered" % marker)
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        lequtis.add_goal("log: %s logged" % marker)
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        lequtis.add_goal("note memo: %s noted" % marker)
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        rep = self._review()
        blob = json.dumps(rep)
        self.assertNotIn(marker, blob)
        for p in self._report_files():
            self.assertNotIn(marker, p.read_text())
        for it in rep["items"]:
            self.assertNotIn("title", it)
            self.assertNotIn("content", it)
            self.assertNotIn("text", it)

    # ---- E6 ------------------------------------------------------------------
    def test_e6_parallel_reviews_never_double_count(self):
        lequtis.add_goal("remember: one")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        tip0 = self._events()[-1][0]
        env = self._env()
        procs = [subprocess.Popen([sys.executable, str(ROOT / "core" / "lequtis.py"), "review"],
                                  cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(8)]
        outs = []
        for p in procs:
            out, err = p.communicate(timeout=180)
            self.assertNotIn("Traceback", err, err)
            outs.append((p.returncode, out, err))
        closed = self._events("review.closed")
        self.assertEqual(len(closed), 8, closed)
        prev = 0
        for seq, _, payload in closed:
            self.assertGreaterEqual(payload["from_seq"], prev, payload)
            self.assertGreaterEqual(payload["to_seq"], payload["from_seq"], payload)
            self.assertEqual(payload["events"], payload["to_seq"] - payload["from_seq"], payload)
            self.assertEqual(payload["to_seq"], seq - 1, payload)
            prev = seq
        nonzero = [p for _, _, p in closed if p["events"] > 0]
        self.assertEqual(len(nonzero), 1, [p["events"] for _, _, p in closed])
        self.assertEqual(nonzero[0]["from_seq"], 0)
        self.assertEqual(nonzero[0]["to_seq"], tip0)
        # every report file on disk is distinct and matches exactly one review.closed sha
        shas = [hashlib.sha256(p.read_bytes()).hexdigest() for p in self._report_files()]
        self.assertEqual(len(shas), 8)
        self.assertEqual(len(set(shas)), 8)
        self.assertEqual(sorted(shas), sorted(p["report_sha256"] for _, _, p in closed))
        self.assertTrue(lequtis.verify_chain()["ok"])


if __name__ == "__main__":
    unittest.main()
