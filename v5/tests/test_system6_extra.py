"""System 6 (memory lifecycle) edge-case tests beyond the frozen M1-M14 file. Non-frozen;
added by Kimi K3 to pin behaviour the frozen text leaves implicit. Red on the system 5 r3
tip is not claimed for this file (it is written after the implementation).
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402

APPROVER = "uid:4242:approver"


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class System6ExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        lequtis.init()

    def tearDown(self):
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        self.tmp.cleanup()

    def _approve(self, gid):
        return operator_tool.record_approval(gid, "approved for the test", principal=APPROVER, by="alan-test")

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[0] == etype]

    def test_forget_matches_every_active_row_and_no_others(self):
        lequtis.add_goal("remember: shared text", key="a")
        r1 = lequtis.run_once()
        lequtis.add_goal("log: shared text", key="b")
        r2 = lequtis.run_once()
        lequtis.add_goal("note memo: shared text", key="c")
        r3 = lequtis.run_once()
        ids = sorted([r1["memory_id"], r2["memory_id"], r3["memory_id"]])
        g = lequtis.add_goal("forget: shared text", key="f")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        with lequtis.connect() as db:
            rows = [dict(x) for x in db.execute("SELECT id, status, content, content_sha256 FROM memory ORDER BY id")]
        self.assertEqual([x["id"] for x in rows], ids)
        for x in rows:
            self.assertEqual((x["status"], x["content"]), ("forgotten", ""))
            self.assertEqual(x["content_sha256"], _sha("shared text"))
        ev = self._events("memory.forgotten")
        self.assertEqual(sorted(e[1]["memory_id"] for e in ev), ids)
        self.assertTrue(lequtis.verify_chain()["ok"])
        # a second forget of the same text finds nothing: memory_absent, nothing appended
        g2 = lequtis.add_goal("forget: shared text", key="f2")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g2["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("memory_absent", r["reason"])
        self.assertEqual(len(self._events("memory.forgotten")), 3)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_forget_with_no_match_changes_nothing(self):
        lequtis.add_goal("remember: alpha")
        lequtis.run_once()
        g = lequtis.add_goal("forget: beta")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("memory_absent", r["reason"])
        with lequtis.connect() as db:
            row = dict(db.execute("SELECT * FROM memory").fetchone())
        self.assertEqual((row["status"], row["content"]), ("active", "alpha"))
        self.assertEqual(self._events("memory.forgotten"), [])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_rejected_note_leaves_old_active_and_rejected_remember_stages_nothing(self):
        lequtis.add_goal("note todo: first")
        old = lequtis.run_once()["memory_id"]
        lequtis.add_goal("note todo: second", key="n2")
        with mock.patch.object(lequtis, "_verify", return_value={"verdict": "rejected", "reason": "forced", "verifier_pid": 1, "worker_self_report_consulted": False}):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        with lequtis.connect() as db:
            rows = [dict(x) for x in db.execute("SELECT * FROM memory")]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["status"], rows[0]["superseded_by"]), (old, "active", None))
        self.assertEqual(self._events("memory.superseded"), [])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_memory_unchanged_does_not_change_status_and_remember_after_forget_appends(self):
        lequtis.add_goal("remember: blue")
        mid = lequtis.run_once()["memory_id"]
        lequtis.add_goal("remember: blue", key="again")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        with lequtis.connect() as db:
            row = dict(db.execute("SELECT * FROM memory").fetchone())
        self.assertEqual((row["status"], row["id"]), ("active", mid))
        g = lequtis.add_goal("forget: blue")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        lequtis.add_goal("remember: blue", key="after-forget")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        with lequtis.connect() as db:
            rows = [dict(x) for x in db.execute("SELECT * FROM memory ORDER BY created")]
        self.assertEqual(len(rows), 2)
        self.assertEqual(sorted(x["status"] for x in rows), ["active", "forgotten"])
        self.assertEqual(len(self._events("memory.unchanged")), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_verify_catches_superseded_content_edit_and_forgotten_content_restore(self):
        lequtis.add_goal("note todo: one")
        lequtis.run_once()
        lequtis.add_goal("note todo: two", key="n2")
        lequtis.run_once()
        with lequtis.connect() as db:
            old = dict(db.execute("SELECT * FROM memory WHERE status='superseded'").fetchone())
            db.execute("UPDATE memory SET content='edited' WHERE id=?", (old["id"],))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "memory_hash_mismatch")
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content=? WHERE id=?", (old["content"], old["id"]))
        self.assertTrue(lequtis.verify_chain()["ok"])
        # forgotten row with content put back but hash kept: hash of content != hash recorded
        lequtis.add_goal("remember: gamma")
        mid = lequtis.run_once()["memory_id"]
        g = lequtis.add_goal("forget: gamma")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            db.execute("UPDATE memory SET content='gamma' WHERE id=?", (mid,))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertIn(v["reason"], ("memory_hash_mismatch", "memory_status_mismatch"))

    def test_memory_absent_does_not_block_the_queue(self):
        lequtis.add_goal("recall: never stored", key="miss")
        lequtis.add_goal("remember: stored after the miss", key="hit")
        r = lequtis.run_once()
        # the missing recall fails closed, then the queue moves on and runs the next goal
        self.assertEqual(r["status"], "succeeded", r)
        self.assertEqual(r["action"], "remember")
        with lequtis.connect() as db:
            st = {x["title"]: x["status"] for x in db.execute("SELECT title, status FROM agenda")}
        self.assertEqual(st["recall: never stored"], "open")
        self.assertEqual(st["remember: stored after the miss"], "complete")
        r2 = lequtis.run_once()
        self.assertEqual(r2["status"], "failed")
        self.assertIn("memory_absent", r2["reason"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_migration_refuses_tampered_56_chain_and_leaves_it_untouched(self):
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        # simulate a 5.6-shaped database (drop the 5.7 columns is not possible in place, so
        # build one from SCHEMA_56 and a broken chain: a 5.6 db with an event removed)
        import sqlite3
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conn = sqlite3.connect(str(Path(d.name) / "lequtis.db"))
        conn.executescript(lequtis.SCHEMA_56)
        conn.execute("INSERT INTO identity(key,value) VALUES('schema_revision','lequtis-os-kernel-5.6')")
        ts = lequtis.now()
        conn.execute("INSERT INTO memory(id,idempotency_key,kind,content,created,updated) VALUES ('m1','k1','semantic','old',?,?)", (ts, ts))
        conn.commit()
        conn.close()
        os.environ["LEQUTIS_STATE"] = d.name
        lequtis._write_anchor(0, lequtis.GENESIS)
        # anchor at 0 but one event in the chain -> chain does not reproduce the anchor
        with lequtis.connect() as db:
            lequtis._append_event(db, "goal.created", {"agenda_id": "x"})
        with self.assertRaises(SystemExit) as cm:
            lequtis.init()
        self.assertIn("anchor", str(cm.exception))
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             "lequtis-os-kernel-5.6")
            cols = {r["name"] for r in db.execute("PRAGMA table_info(memory)")}
        self.assertNotIn("status", cols)
        self.assertEqual(self._events("schema.migrated"), [])


    def test_note_labels_are_independent_and_same_label_supersedes_only_itself(self):
        lequtis.add_goal("note todo: a")
        a = lequtis.run_once()["memory_id"]
        lequtis.add_goal("note shopping: b", key="n2")
        b = lequtis.run_once()["memory_id"]
        with lequtis.connect() as db:
            st = {x["id"]: x["status"] for x in db.execute("SELECT id, status FROM memory")}
        self.assertEqual(st, {a: "active", b: "active"})
        self.assertEqual(self._events("memory.superseded"), [])
        lequtis.add_goal("note todo: c", key="n3")
        c = lequtis.run_once()["memory_id"]
        with lequtis.connect() as db:
            rows = {x["id"]: dict(x) for x in db.execute("SELECT * FROM memory")}
        self.assertEqual((rows[a]["status"], rows[a]["superseded_by"]), ("superseded", c))
        self.assertEqual((rows[b]["status"], rows[b]["superseded_by"]), ("active", None))
        self.assertEqual((rows[c]["status"], rows[c]["superseded_by"]), ("active", None))
        sup = self._events("memory.superseded")
        self.assertEqual(len(sup), 1)
        self.assertEqual((sup[0][1]["memory_id"], sup[0][1]["superseded_by"]), (a, c))
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_forget_two_identical_log_rows_blanks_both_and_verify_ok(self):
        lequtis.add_goal("log: same line")
        first = lequtis.run_once()
        lequtis.add_goal("log: same line", key="l2")
        second = lequtis.run_once()
        self.assertEqual((first["status"], second["status"]), ("succeeded", "succeeded"))
        ids = [first["memory_id"], second["memory_id"]]
        self.assertNotEqual(ids[0], ids[1])
        g = lequtis.add_goal("forget: same line", key="f")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        with lequtis.connect() as db:
            rows = [dict(x) for x in db.execute("SELECT * FROM memory ORDER BY id")]
        self.assertEqual([x["id"] for x in rows], sorted(ids))
        for x in rows:
            self.assertEqual((x["status"], x["content"]), ("forgotten", ""))
            self.assertEqual(x["content_sha256"], _sha("same line"))
        ev = self._events("memory.forgotten")
        self.assertEqual(sorted(e[1]["memory_id"] for e in ev), sorted(ids))
        self.assertTrue(lequtis.verify_chain()["ok"])
        lequtis.add_goal("recall: same line", key="rc")
        rr = lequtis.run_once()
        self.assertEqual(rr["status"], "failed")
        self.assertIn("memory_absent", rr["reason"])

    def test_forget_absent_text_with_approval_fails_closed(self):
        lequtis.add_goal("remember: alpha")
        lequtis.run_once()
        lequtis.add_goal("log: gamma")
        lequtis.run_once()
        with lequtis.connect() as db:
            before = [dict(x) for x in db.execute("SELECT * FROM memory ORDER BY id")]
        g = lequtis.add_goal("forget: beta")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("memory_absent", r["reason"])
        self.assertEqual(self._events("memory.forgotten"), [])
        with lequtis.connect() as db:
            after = [dict(x) for x in db.execute("SELECT * FROM memory ORDER BY id")]
        self.assertEqual(after, before)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_prior_failure_attached_when_a_later_goal_succeeds(self):
        # Q ruling 28 Dec 18:56 UTC: an approved forget of absent text fails memory_absent and
        # the queue moves on; the returned result for the later goal carries prior_failure.
        g = lequtis.add_goal("forget: never stored")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        self._approve(g["id"])
        lequtis.add_goal("log: second", key="log-second")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        self.assertEqual(r["action"], "log")
        pf = r.get("prior_failure")
        self.assertIsInstance(pf, dict, r)
        self.assertEqual(pf["agenda_id"], g["id"])
        self.assertEqual(pf["status"], "failed")
        self.assertIn("memory_absent", pf["reason"])
        with lequtis.connect() as db:
            st = db.execute("SELECT status FROM agenda WHERE id=?", (g["id"],)).fetchone()["status"]
        self.assertEqual(st, "open")
        self.assertTrue(lequtis.verify_chain()["ok"])


if __name__ == "__main__":
    unittest.main()
