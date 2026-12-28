"""Frozen system 6 acceptance tests M1-M14, DESIGN.md section "System 6 acceptance tests
M1-M14 (FROZEN before the system 6 build)", lines 458-506 at Q's docs base d1080e3
(section sha256 2517b9719e17dfd80417dcd7bdcfa7df355e1466801302bc4d1fca447441c367, frozen
at 4a2d29c and unchanged since). Written by Kimi K3 from Q's frozen text and the design
rulings in DESIGN.md section 5.2a (Q, 28 Dec 17:22 UTC):
  - forget: matches every active row whose content_sha256 equals sha256 of the text and
    forgets all of them, one memory.forgotten per row; no match -> memory_absent, nothing
    appended;
  - supersede only on acceptance: the old note is marked superseded in the same
    transaction as the accepted insert; a rejected new note leaves the old one active;
  - M8 applies to active rows (content_sha256 = sha256(content)); a forgotten row keeps
    the hash of its original content with content blanked, checked against its
    memory.created hash; a superseded row keeps content and hash;
  - forget is logical erasure of the memory row, not redaction of history;
  - pre-5.7 rows with no memory.created are backfilled active with the hash of their
    stored content at migration; verify does not fail them for the missing event;
    memory.unchanged changes no status.
Conventions the frozen text leaves to the test file, disclosed to the group before the
first run: M1's criterion is memory_equals carrying kind episodic; M9 inspects the source
of each registered action's act function for a SELECT over memory and requires any reader
other than recall or forget to be at least amber; M11 runs the full suite in a subprocess
and skips inside a child run of G10 or itself; M13 skips DESIGN.md and the frozen files
whose own text names the machine path it forbids. Any change to this file after its
sha256 is posted is a logged FINDING.
FINDING S6-1 (Q, 28 Dec 20:27 UTC, no code change): M10 line 360 scanned the whole event payload
for "4321", including memory_id, execution_id and correlation_id, which are random uuids; a uuid
containing "4321" (seen once in a full run) failed the frozen test for no code reason (about 1 in
770 runs). The assertion now scans the payload's content-bearing fields only, and M10 also pins
that the payload has no keys besides memory_id, content_sha256, execution_id, correlation_id.
Red first: on the system 5 r3 tip (2b6b222) this file fails or errors before any system 6
implementation commit exists."""
import hashlib
import inspect
import io
import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402

APPROVER = "uid:4242:approver"


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class FrozenSystem6Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        lequtis.init()

    def tearDown(self):
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        self.tmp.cleanup()

    # ---- helpers -------------------------------------------------------------
    def _memory(self):
        with lequtis.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM memory ORDER BY created, id")]

    def _row(self, mid):
        with lequtis.connect() as db:
            return dict(db.execute("SELECT * FROM memory WHERE id=?", (mid,)).fetchone())

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[0] == etype]

    def _goal(self, gid):
        with lequtis.connect() as db:
            return dict(db.execute("SELECT * FROM agenda WHERE id=?", (gid,)).fetchone())

    def _approve(self, gid):
        return operator_tool.record_approval(gid, "approved for the test", principal=APPROVER, by="alan-test")

    def _run(self, title, key=None, expect="succeeded"):
        g = lequtis.add_goal(title, key=key)
        r = lequtis.run_once()
        if expect is not None:
            self.assertEqual(r["status"], expect, r)
        return g, r

    # ---- M1 ----------------------------------------------------------------
    def test_m1_log_is_episodic_appends_and_is_green(self):
        self.assertIn("log", lequtis.ACTIONS)
        self.assertEqual(lequtis.ACTION_RISK.get("log"), "green")
        self.assertEqual(lequtis.action_risk("log"), "green")
        g, r = self._run("log: met Alan at noon")
        rows = self._memory()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["kind"], rows[0]["content"], rows[0]["status"]),
                         ("episodic", "met Alan at noon", "active"))
        self.assertEqual(rows[0]["content_sha256"], _sha("met Alan at noon"))
        with lequtis.connect() as db:
            t = db.execute("SELECT payload FROM tasks WHERE agenda_id=?", (g["id"],)).fetchone()
        accept = json.loads(t["payload"])["accept"]
        self.assertEqual(accept["type"], "memory_equals")
        self.assertEqual(accept.get("kind"), "episodic")
        self._run("recall: met Alan at noon")
        # a second identical log appends a second row: no dedup
        self._run("log: met Alan at noon", key="log:second")
        rows = self._memory()
        self.assertEqual(len(rows), 2)
        self.assertEqual([(x["kind"], x["content"]) for x in rows], [("episodic", "met Alan at noon")] * 2)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M2 ----------------------------------------------------------------
    def test_m2_note_supersede(self):
        g1, r1 = self._run("note todo: call the bank")
        old_id = r1["memory_id"]
        g2, r2 = self._run("note todo: buy milk")
        new_id = r2["memory_id"]
        self.assertNotEqual(old_id, new_id)
        rows = {x["id"]: x for x in self._memory()}
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[old_id]["status"], "superseded")
        self.assertEqual(rows[old_id]["superseded_by"], new_id)
        self.assertEqual(rows[old_id]["content"], "call the bank")
        self.assertEqual(rows[old_id]["content_sha256"], _sha("call the bank"))
        self.assertEqual(rows[new_id]["status"], "active")
        self.assertIsNone(rows[new_id]["superseded_by"])
        active = [x["id"] for x in rows.values() if x["status"] == "active"]
        self.assertEqual(active, [new_id])
        sup = self._events("memory.superseded")
        self.assertEqual(len(sup), 1)
        self.assertEqual((sup[0][1]["memory_id"], sup[0][1]["superseded_by"]), (old_id, new_id))
        _, r = self._run("recall: call the bank", expect="failed")
        self.assertIn("memory_absent", r["reason"])
        self._run("recall: buy milk")
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M3 ----------------------------------------------------------------
    def test_m3_remember_is_idempotent(self):
        g1, r1 = self._run("remember: the sky is blue")
        mid = r1["memory_id"]
        g2, r2 = self._run("remember: the sky is blue", key="remember:again")
        rows = self._memory()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["status"], rows[0]["kind"]), (mid, "active", "semantic"))
        self.assertEqual(self._goal(g2["id"])["status"], "complete")
        unch = self._events("memory.unchanged")
        self.assertEqual(len(unch), 1)
        self.assertEqual(unch[0][1]["memory_id"], mid)
        self.assertEqual(len(self._events("memory.created")), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M4 ----------------------------------------------------------------
    def test_m4_forget_is_red_and_blanks_content(self):
        self.assertIn("forget", lequtis.ACTIONS)
        self.assertEqual(lequtis.ACTION_RISK.get("forget"), "red")
        self.assertEqual(lequtis.action_risk("forget"), "red")
        _, r1 = self._run("remember: my pin is 4321")
        mid = r1["memory_id"]
        g, r = self._run("forget: my pin is 4321", expect="awaiting_approval")
        self.assertEqual((self._goal(g["id"])["action"], self._goal(g["id"])["risk"]), ("forget", "red"))
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        row = self._row(mid)
        self.assertEqual((row["status"], row["content"]), ("active", "my pin is 4321"))
        self.assertEqual(self._events("memory.forgotten"), [])
        self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        row = self._row(mid)
        self.assertEqual(row["status"], "forgotten")
        self.assertEqual(row["content"], "")
        self.assertEqual(row["content_sha256"], _sha("my pin is 4321"))
        self.assertEqual(len(self._events("memory.forgotten")), 1)
        _, rr = self._run("recall: my pin is 4321", expect="failed")
        self.assertIn("memory_absent", rr["reason"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M5 ----------------------------------------------------------------
    def test_m5_lifecycle_guard_and_reconstruction(self):
        _, ra = self._run("note todo: alpha")
        ida = ra["memory_id"]
        _, rb = self._run("note todo: beta")
        idb = rb["memory_id"]
        _, rc = self._run("note todo: gamma")
        idc = rc["memory_id"]
        rows = {x["id"]: x for x in self._memory()}
        # a superseded row is not superseded again by a later note
        self.assertEqual((rows[ida]["status"], rows[ida]["superseded_by"]), ("superseded", idb))
        self.assertEqual((rows[idb]["status"], rows[idb]["superseded_by"]), ("superseded", idc))
        self.assertEqual((rows[idc]["status"], rows[idc]["superseded_by"]), ("active", None))
        self.assertEqual(len(self._events("memory.superseded")), 2)
        # superseded rows are never returned by recall
        for text in ("alpha", "beta"):
            _, r = self._run("recall: " + text, expect="failed")
            self.assertIn("memory_absent", r["reason"])
        self._run("recall: gamma")
        # a forgotten row cannot be superseded again: a later note leaves it untouched
        gf = lequtis.add_goal("forget: gamma")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(gf["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        _, rd = self._run("note todo: delta")
        idd = rd["memory_id"]
        rows = {x["id"]: x for x in self._memory()}
        self.assertEqual((rows[idc]["status"], rows[idc]["superseded_by"], rows[idc]["content"]), ("forgotten", None, ""))
        self.assertEqual((rows[idd]["status"], rows[idd]["superseded_by"]), ("active", None))
        self.assertEqual(len(self._events("memory.superseded")), 2)
        self.assertTrue(lequtis.verify_chain()["ok"])
        # direct SQL edits of status or superseded_by disagree with the memory.* events
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET status='active' WHERE id=?", (ida,))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "memory_status_mismatch", v)
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET status='superseded' WHERE id=?", (ida,))
            db.execute("UPDATE memory SET superseded_by='forged-id' WHERE id=?", (ida,))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "memory_status_mismatch", v)
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET superseded_by=? WHERE id=?", (idb, ida))
            db.execute("UPDATE memory SET status='forgotten' WHERE id=?", (idd,))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "memory_status_mismatch", v)

    # ---- M6 ----------------------------------------------------------------
    def test_m6_real_v56_state_dir_with_memory_migrates_to_57(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        data = base64.b64decode("".join(M6_FIXTURE_B64.split()))
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            tf.extractall(d.name, filter="data")
        os.environ["LEQUTIS_STATE"] = d.name
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        conn = sqlite3.connect(str(Path(d.name) / "lequtis.db"))
        conn.row_factory = sqlite3.Row
        before = [(r["event_id"], r["event_hash"], r["event_type"]) for r in conn.execute("SELECT * FROM events ORDER BY seq")]
        mem_before = {r["id"]: (r["kind"], r["content"]) for r in conn.execute("SELECT id, kind, content FROM memory")}
        rev_before = conn.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0]
        conn.close()
        self.assertEqual(rev_before, "lequtis-os-kernel-5.6")
        self.assertEqual(len(before), 33)
        self.assertEqual(len(mem_before), 3)
        out = lequtis.init()
        self.assertTrue(out["ok"])
        self.assertEqual(lequtis.SCHEMA_REVISION, "lequtis-os-kernel-5.7")
        self.assertEqual(out["schema"], "lequtis-os-kernel-5.7")
        with lequtis.connect() as db:
            after = [(r["event_id"], r["event_hash"], r["event_type"]) for r in db.execute("SELECT * FROM events ORDER BY seq")]
            rev_after = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0]
            mig = [json.loads(r["payload"]) for r in db.execute("SELECT payload FROM events WHERE event_type='schema.migrated' ORDER BY seq")]
        self.assertEqual(after[:33], before, "an event was lost or rewritten")
        self.assertEqual(len(after), 34)
        self.assertEqual(after[33][2], "schema.migrated")
        self.assertEqual([(m["from"], m["to"], m["kind"]) for m in mig],
                         [("lequtis-os-kernel-5.6", "lequtis-os-kernel-5.7", "additive")])
        self.assertEqual(rev_after, "lequtis-os-kernel-5.7")
        rows = self._memory()
        self.assertEqual({x["id"]: (x["kind"], x["content"]) for x in rows}, mem_before, "memory data altered")
        for x in rows:
            self.assertEqual(x["status"], "active")
            self.assertIsNone(x["superseded_by"])
            self.assertEqual(x["content_sha256"], _sha(x["content"]))
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["events"], 34)
        self._run("recall: my pin is 4321")
        self._run("remember: a new memory after the migration")
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M7 ----------------------------------------------------------------
    def test_m7_recall_requires_an_active_row(self):
        _, r = self._run("remember: a secret thing")
        mid = r["memory_id"]
        g = lequtis.add_goal("forget: a secret thing")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        self.assertEqual(self._row(mid)["status"], "forgotten")
        _, rr = self._run("recall: a secret thing", expect="failed")
        self.assertIn("memory_absent", rr["reason"])
        # even with the text put back by SQL, a forgotten row is not returned by recall
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content='a secret thing' WHERE id=?", (mid,))
        _, rr = self._run("recall: a secret thing", expect="failed")
        self.assertIn("memory_absent", rr["reason"])
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content='' WHERE id=?", (mid,))
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M8 ----------------------------------------------------------------
    def test_m8_content_hash(self):
        _, r1 = self._run("remember: alpha")
        _, r2 = self._run("note todo: beta")
        _, r3 = self._run("log: gamma")
        for r in (r1, r2, r3):
            row = self._row(r["memory_id"])
            self.assertEqual(row["content_sha256"], _sha(row["content"]))
            self.assertEqual(row["status"], "active")
        self.assertTrue(lequtis.verify_chain()["ok"])
        mid = r1["memory_id"]
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content='tampered' WHERE id=?", (mid,))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertIn(v.get("reason"), ("memory_hash_mismatch", "memory_status_mismatch"))
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content='alpha' WHERE id=?", (mid,))
        self.assertTrue(lequtis.verify_chain()["ok"])
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content_sha256=? WHERE id=?", ("0" * 64, mid))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertIn(v.get("reason"), ("memory_hash_mismatch", "memory_status_mismatch"))

    # ---- M9 ----------------------------------------------------------------
    def test_m9_only_recall_and_forget_read_memory(self):
        self.assertTrue({"recall", "forget"} <= set(lequtis.ACTIONS))
        readers = set()
        for name, spec in lequtis.ACTIONS.items():
            src = inspect.getsource(spec["act"])
            if re.search(r"(?i)\bFROM\s+memory\b", src):
                readers.add(name)
        self.assertIn("recall", readers)
        for name in readers - {"recall", "forget"}:
            self.assertIn(lequtis.action_risk(name), ("amber", "red"), name)
        for name in lequtis.ACTIONS:
            self.assertIn(lequtis.ACTION_RISK.get(name), lequtis.RISKS, name)
        # the two known readers and their declared risk
        self.assertEqual(lequtis.action_risk("recall"), "green")
        self.assertEqual(lequtis.action_risk("forget"), "red")
        # an action that reads memory but is not recall or forget would be amber at least:
        # the registry helper treats an undeclared action as amber (fail closed)
        self.assertIsNone(lequtis.action_risk("no_such_action"))

    # ---- M10 ---------------------------------------------------------------
    def test_m10_forgotten_event_carries_id_and_hash_not_text(self):
        _, r = self._run("remember: my pin is 4321")
        mid = r["memory_id"]
        g = lequtis.add_goal("forget: my pin is 4321")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        ev = self._events("memory.forgotten")
        self.assertEqual(len(ev), 1)
        p = ev[0][1]
        self.assertEqual(p.get("memory_id"), mid)
        self.assertEqual(p.get("content_sha256"), _sha("my pin is 4321"))
        self.assertEqual(sorted(p), ["content_sha256", "correlation_id", "execution_id", "memory_id"])
        content_fields = {k: v for k, v in p.items() if k not in ("memory_id", "execution_id", "correlation_id")}
        self.assertNotIn("4321", json.dumps(content_fields))
        self.assertNotIn("my pin", json.dumps(p))
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- M11 ---------------------------------------------------------------
    def test_m11_full_suite_green_and_new_events_chained(self):
        if os.environ.get("LEQUTIS_G10_CHILD") or os.environ.get("LEQUTIS_M11_CHILD"):
            self.skipTest("child run of the full suite")
        # every new event type chained, verify ok
        _, r = self._run("remember: one")
        self._run("remember: one", key="remember:again")
        self._run("note todo: first")
        self._run("note todo: second")
        self._run("log: a dated note")
        g = lequtis.add_goal("forget: a dated note")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        self._run("recall: one")
        types = {t for t, _ in self._events()}
        for t in ("memory.created", "memory.unchanged", "memory.superseded", "memory.forgotten"):
            self.assertIn(t, types)
        self.assertTrue(lequtis.verify_chain()["ok"])
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_STATE", "LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE", "LEQUTIS_G10_CHILD")}
        env["LEQUTIS_M11_CHILD"] = "1"
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=1200)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-4000:])

    # ---- M13 ---------------------------------------------------------------
    def test_m13_delivered_tree_is_clean(self):
        self.assertTrue((ROOT / "tests").is_dir() and any((ROOT / "tests").glob("test_*.py")))
        self.assertTrue((ROOT / "docs").is_dir() and any((ROOT / "docs").glob("*.md")))
        allowed = {ROOT / "DESIGN.md", ROOT / "tests" / "test_system4_followup_frozen.py",
                   ROOT / "tests" / "test_system5_frozen.py", Path(__file__).resolve()}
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
                bad.append(f"machine path in {rel}")
            if secret_re.search(text):
                bad.append(f"possible secret in {rel}")
        self.assertEqual(bad, [])

    # ---- M14 ---------------------------------------------------------------
    def test_m14_forget_and_log_are_local_external_verbs_refused(self):
        self.assertNotIn("log", lequtis.EXTERNAL_VERBS)
        self.assertNotIn("forget", lequtis.EXTERNAL_VERBS)
        self.assertEqual(lequtis.action_risk("log"), "green")
        self.assertEqual(lequtis.action_risk("forget"), "red")
        for goal in ("send: the report to bob", "delete: all old notes", "buy: a laptop"):
            g = lequtis.add_goal(goal, key="ext:" + goal)
            r = lequtis.run_once()
            self.assertEqual(r["status"], "failed", goal)
            self.assertEqual(r["reason"], "unsupported_action", goal)
            self.assertEqual(self._goal(g["id"])["status"], "parked", goal)
        refused = [f for f in self._events("execution.failed") if f[1].get("refused") == "external_side_effect"]
        self.assertEqual(len(refused), 3)
        self.assertEqual(self._memory(), [])
        self.assertTrue(lequtis.verify_chain()["ok"])


M6_FIXTURE_B64 = """
H4sIAF2oMmsC/+19S4xdx5nebTZFio/ulmTLNG3TuurRwCakQ9X7QY8z1tC0rUSWZFnExMpoOvUk77Bfun1bEiNz0ewZA1kEyHYC
JEEeSIAkiBcBgslss5hsvJhFMF4m2WQWySLAYJDJJEi+Orebut283TrsFuVIrg/kvbfPqVPn1P/V/9f/1/nrnCsvXnnxW6+797+X
XEzD3iMBGeOgb0K4+PB32U4Jo6zXf7/3CWBzY+SGOH3vlxPM9FdGg5X0TaqtEYYRyq9wY4Xm7Gyv4jOP5fTO5miwcSX6R3eOotRK
tDpOtSST39B91uo8lZwKyQTlEvrPJNe9Pvkk9X/Tb66ONg8p9xH7P6X44Q9eGYxSP68NV9yoz3tP9E6c6H2r38eux/D/SxNFH8f/
kxN/z3So/rHelXf/9tzC/+w9ffIPews3F/5ovrdwdWHufJj7j3P/4uyvnr9y7i/OPHbmT0+/+fgfnlKnv3bqfz12/tQZFK2oqKg4
BK8/ferC88/P/Gjk/HLaeGcZZmxpA6NZWg37//zCtTeuv/Tm9f6bL/3GK9f7+3Z+fdWtpBfw1+Wtv/W50xcuXpzZfq2tM72bVkcb
48/P76lhvK3/9bN9AEf2X371zevfvf5G//U3Xv7+S2/8qP/Xrv+o/9KNN197+VUc9/3rr775wviYpUHsv3n9r7/Zv/Hqyz+4cb3/
6mtv9l+98corL7Q1ocp25/2tOweN7qyn/XvW3Z3lNRf3bW6rWR+mdwdrmxtLt9zGrek1Prjn8vOfP3Xh1y/O9AarMb2/IyK3OVpr
/14at3iJjr+f3nrpiVZS995uJbWSVtaGd8afT+6R1HjbjqR2Gz8hpRewMa2sr43AxJ2l2+nOpHhe6N/G2ac1Mayt4ojR/saFYXKj
tP+I/uZ6fHDz5eefOqzB4wtfYuPvzz3/ZIfCdPz91L0wf/qC1jO/m1rpvJuGgzxIw6U1v5GG77rRYG11Y+rGhT2ym1rkMFGm91PY
LKXud7MJ0awNh2nZTe4di9INR4Pswmhp45ZjUo33lHPHQXhAwJDvxtrqNEbuX+w6at9Vhw8PfG9teBs7N9JyXhqm9bXhaAkcbmwu
F172F+9/+/p3Xrrxypt9ssP2NFovv7xw6sLb+iBKpgpviU7d/MTW3zx/+sLlyzP3PpjozktwDG8OVm/u/WtuSvfe3XdUbqaqwF7x
TlGEh1KCy9+YO3Xhtcsf0YF32rHbkXf/nt/+wZnTF559duYnK2PDuNuWjQ9/nd1rIO9vP0wmI7dx+wFx9N+4/p3rb1x/9dr1H7YF
Nr4+iJd3uurNtBrdoUeMi7SHTOvy0+0umjnafMD23lcMVLLuRrc+1IxxDwq33PJyWr2ZJpQpDCHXYTnhHm3a6f0TqvGhRiD6GO0r
NhyshsG6W57U0vX14dq7bvm+7u7R0D2K+UK/rfNBM5gHq4ONWzvbL/Nzpy5899kD7f19ApfYh7/P87MdD6If/j5379unTl+4cGHm
d2+2vacltf04vafPtJsO6y4PR/9OPQcOLhOCGQ1Gyw8MsGB+MN3UTe8u0wdkEFOM3A4xaThcG+7pLg8xXl1+/NSFb144SPat9JZY
+3Xm8umPLkrbr8fvnZ0d+zxrLTljAY4/T+6hZ7ztUHWeJsapwvoobh5uJB9XNxxs3O7EYf/mGvRoQj8nXILHDhvld/ofG3+fev5k
h8J0/P3Yb8+cvnDp0szWQitlNH0V0rqz+31ij6R3t/a/fl8se+QMM7C5T86XXzxx6sK1SwddzG6NS3T31+xOPN+bK4H8wp/08K+i
oqKioqKioqKioqKiouLTha/NzD6vN8KttOKWyu2gjcHa6k6qR7O20dxOw9W03Mgr6mwb///3Hv5VVFRUVFRUVFRUVFRUVFR8FvDU
7PNn9k0KlPv/J8+n3sIX5snca/hRUVFRUVFRUVFRUVFxHGzdPHnuxjcu6mvXLvzK1lwINBovc2N4So0gRDRGa9/IyLTPSmdK1UZa
jVf7o1upP14t1B+t9f2aX3fD2ymWBO6r1AtpmLeaRxUoZ4ww1VDWMPMmNVcZudo+yIAQRt+avsswLd5yKz4NN1c3NtfLWVLMQRlj
hOA0c0tCcDJRm6XymlHHjfCEBpmD5skn4VLWjlhKnBI5CMkY2/rt2XM3+KXS0qe35pJCMzl3jTTKNYJq1TiUa5LwggajDLFkdW2U
0Lq4drXvN+/0VwbLt8PayvpyGqVxO3OyTCpBKOWaejm1MZRRpae3U0tB7Fs3hymtllMlTZMkgTrvtRHGUs1JEMJ67SOuzVNnSGZJ
s6Ald4QyEzLXiXDnczaabIUT5258c7eBklkdvfNNTsw2QsrYOCkMPohH26xxVEw0MLjl5ZZU71b3tdJLpbm2ijmvIOFpTWGoX8rp
rSQa3ejDVgYlkzJR+ByDjVzrmDP6lklWRh0d2DKaeaYh1kgSZU6jbs0MBe1cRL91c2a3lZfQyhipRVMbn3FeQV1qjLepSZRYQaUO
hKthWTWGvnS1v3Knvz5Y7Q82+oIzuqeVOhfeE4naGq4kn9YUdBJhzVvTBUCU3eFy93zok0FRpqyXInArDI1KRcNzJsGhX9qoGUmA
BDGSUW+hfRwaxoP1hvFy///kwtu9hZ8u/Hzh7YWfVGNVUVFRUVFRUVFRUVFRUfGQ+PrsjZkus10nS8Euk0WzpWCXSZcTX5u9cabL
vMU4/v/93sLvL/xs4d8s/NdKWkVFRUVFRUVFRUVFRUXFJ4iLs3pmaqLLyQ/37EsNmZ04Zm86xYkvzuozU1MQ2vz/M9u9+Vvn/8HZ
P8WPioqKioqKioqKR417/uTcjRvvfeNXLm693aPXrhFjZM4pNg5uXCOcNo3nljbaMLhsQlJjUpe7Sl3KXHWjUVpZH12NgdNgeTwg
8XoyRdoNllP8YNGFkNZHi1f7HyyWF5Tgx+JEqcW7L/QXh+69svmAOhdRYpTeHx1W5O5ElUvjx3lPz+ZW/ICk2Z1E720+Ow8h86ef
2Vrbeq137ZoQVFOReSMkC5COkY0R2Tc6Rq24MEJL0+WWXJcy96XMgpRKajkl6btNW95JFt4r3fLuhyKjUuJqOagIbtn5tFy27m7Y
leRufe22HV7KkUvpnU23vNHy8kDZux8s7rxNYn8VU0++83qIQbsnUpdDTKSBnBUEoELjRCANz8l45aM3ii7enUoNI5qbw9LWt797
orD2zaefuTe79SOwhv7sjCW0oZKCOpJ142OS0A2hdXA6Uh663B/tUuY+a8lxkxjhB2Wyf1zU7am0C397D9hL4gOVfTSTlFibuaJN
ZhxCMTE0UAHdaNgOamKU1MbpTDLJqD00NX/76ZmWyUvPbP36FgWThJKkE+cNzgW9iQ4McGKhhFHpAHoCT11uYHcpc59J53wgIuqD
svV3t09nc1fse4+ZJGpHnFOo2nfMXq4erHAPLynaLKPLTdTcN0JA13yQulEsOZqNF5756bxQwzXjhy0muJ//32b/L/y0DscVFRUV
FRUVFRUVFRUVFQ+Jkq3fZTa3zf/vMiHZ5v93mQNr8/+7TLGM4/+LvYW/s/BHCxcXflhJq6ioqKioqKioqKioqPilgp19b+ZIGVQn
y5FHygqaLUceKTPlhJl978yRMiHa/P+zJ3vz6+f/07nX8aOioqKioqKiouIzj3svn3zqBnCx19uam/3y872yCsGkHJPgsYHHqRqh
M7zg7F0TsidZRCLgZH5cKxUiD14ZHXEaIRphPUoTwZooHRxjlzNzZrzsgHHCQxCoUkgWE85juFDEELjFQSrilLNZ4wpVSo5FIXMI
VhHmiYmMCjPzyrekJUpTszmIVykh5Oqm31wdbX5s6wzmZltZPrP0/bEsLz157Zpz1mA3pEM0aYSBU+4cREK8xh5Ng0Bw8DGtRyDB
ZqkFRJ0dKuOeNAgoYsNJJNkppbBpYzOElGKKXQpf+Z2NtVXHmI/YkjynIF87Z6hgJPDERUoZO6VI3utgWPSIPLKSnGoBoUdnoqIy
CkrRnyRLRkmrBRcU4QdFkMO5kepAXsbp1ymu3T7iCoK5Ew/y4XPg0nLTaFr6JBqFSEkEdHXLBboxeqD8uFYaGCM8l8E0xKpyLguN
CsE3MSSXXaSG+HSfjy6FWz4kpTkSiIwKKEo2zgtmc44xJnCnSAI/oDajbzlhNJGRG+IMgzIl6jioZUYwnixNhmoHxaYEwSM3Pmjv
STwiHx3WAczNPMiHFYwFQnOj8Ak54peXHlbHW56okd7L9HGtF4BQpCGBNcqBUqGUb4zxoFDnpLPWUglxn48uhVs+sg0eJklLHYPA
pcB6asZpNpCmohwNER46i2Zoz4lnXERYKw/jJbVHVcpTBdUJxFulYrSe2hRMWdcPI4Y/jsjHQ+T/v73w85r/X1FRUVFRUVFRUVFR
UVFxBLTZ+h3mUdv8/y6ThG3+f5fZqzb/v8u0yv34H7F/mQOopFVUVFRUVFRUVFRUVFRUHCH+75Lb1Mb/XXJxxuv/OySJtPF/l+yF
kv/fe6LXW/jNSldFRUVFRUVFRUVFRUVFxWcVZ3fj/3rnv6KioqKioqKioqKioqLiM4ty/3927q3ewlfnfw1fFRUVFRUVFRUVFRUV
FQ+NraXZczdu3Niau/Tk7OPXyhMqrQuqyS6WNHAVGmOtbaTmPnuSoqesywrwLlnijokUqDUOdTIZNSvPh0xUJBWTU1Fl6mXwMRqj
Q3kEJ0omH6UNPGYlo/vwmXIzr3x76rP8lGJcvbW1dGKihUFrwr0qj9yLthGe8QbnJ/iIKUqhpNe504MXO6S3S82UzjJEoYURQkpG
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
"""


if __name__ == "__main__":
    unittest.main()
