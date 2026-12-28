"""System 3 (senses / actions) acceptance tests, DESIGN.md section 3: A1-A5.

Written before the actions exist. On v5.4.1 this file fails: `note` and `recall`
are not actions yet, the action registry does not exist, and a rejected goal is
retried without a cap.
"""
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
import verifier_main  # noqa: E402

FORCED_REJECT = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}

# Every one of these would touch the world outside the state directory. Until the approval
# gate (system 4) exists they must be refused by parse, before any act, and parked.
EXTERNAL_GOALS = [
    "send: email bob the report",
    "email: bob@example.com about the invoice",
    "buy: a new laptop",
    "order: 500 widgets",
    "pay: the invoice",
    "call: the bank",
    "post: hello world to the timeline",
    "delete: all old notes",
    "publish: the draft",
    "upload: the file to the server",
    "transfer: 100 euro to bob",
    "book: a table for two",
    "subscribe: the newsletter",
    "deploy: the site",
    "send money to bob",
]


class System3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _count(self, table):
        with lequtis.connect() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def _events(self, etype=None):
        with lequtis.connect() as db:
            if etype:
                return [json.loads(r["payload"]) for r in db.execute(
                    "SELECT payload FROM events WHERE event_type=? ORDER BY seq", (etype,))]
            return [r["event_type"] for r in db.execute("SELECT event_type FROM events ORDER BY seq")]

    def _goal_status(self, gid):
        with lequtis.connect() as db:
            return db.execute("SELECT status FROM agenda WHERE id=?", (gid,)).fetchone()[0]

    def _artifact(self, corr):
        return json.loads((lequtis.artifact_root() / (corr + ".json")).read_text())

    # ---- A1: red test first; the action exists and its work is verified ----

    def test_a1_note_is_supported_and_verified(self):
        lequtis.init()
        lequtis.add_goal("note shopping: buy milk")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        with lequtis.connect() as db:
            m = db.execute("SELECT * FROM memory").fetchall()
            self.assertEqual(len(m), 1)
            self.assertEqual((m[0]["kind"], m[0]["content"]), ("note:shopping", "buy milk"))
            t = db.execute("SELECT * FROM tasks").fetchone()
            self.assertEqual(t["action"], "note")
            self.assertEqual(json.loads(t["result"])["kind"], "note:shopping")
        self.assertEqual(self._count("memory_staging"), 0)
        a = self._artifact(r["correlation_id"])
        self.assertEqual((a["kind"], a["content"], a["label"]), ("note:shopping", "buy milk", "shopping"))
        self.assertIn("execution.acted", self._events())
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_a1_recall_is_a_sense_over_persisted_memory(self):
        lequtis.init()
        lequtis.add_goal("remember: the sky is blue")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            mem_id = db.execute("SELECT id FROM memory").fetchone()[0]
        lequtis.add_goal("recall: the sky is blue")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        with lequtis.connect() as db:
            t = db.execute("SELECT * FROM tasks WHERE action='recall'").fetchone()
            res = json.loads(t["result"])
            self.assertEqual(res["found"], True)
            self.assertEqual(res["memory_ids"], [mem_id])
        self.assertEqual(self._count("memory"), 1)
        self.assertEqual(self._count("memory_staging"), 0)
        a = self._artifact(r["correlation_id"])
        self.assertEqual((a["found"], a["memory_ids"], a["content"]), (True, [mem_id], "the sky is blue"))
        self.assertIn("execution.observed", self._events())
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_recall_of_unknown_memory_fails_closed_then_parks(self):
        lequtis.init()
        g = lequtis.add_goal("recall: the moon is cheese")
        trace = []
        for _ in range(lequtis.MAX_ATTEMPTS):
            r = lequtis.run_once()
            self.assertEqual(r["status"], "failed")
            self.assertIn("memory_absent", r["reason"])
            trace.append((r["status"], self._goal_status(g["id"])))
        self.assertEqual(trace, [("failed", "open"), ("failed", "open"), ("failed", "parked")])
        self.assertEqual(lequtis.run_once()["status"], "idle")
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(self._count("memory_staging"), 0)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- A2: every action declares a criterion the verifier implements ----

    def test_a2_every_action_declares_a_criterion_the_verifier_implements(self):
        lequtis.init()
        for goal in ("remember: the sky is blue", "note shopping: buy milk", "recall: the sky is blue"):
            lequtis.add_goal(goal)
            r = lequtis.run_once()
            self.assertEqual(r["status"], "succeeded", r)
        seen = set()
        with lequtis.connect() as db:
            tasks = db.execute("SELECT * FROM tasks ORDER BY created").fetchall()
            sealed = sorted(json.loads(r["payload"])["criterion_sha256"]
                            for r in db.execute("SELECT payload FROM events WHERE event_type='criterion.sealed'"))
            sealed_now = []
            for t in tasks:
                accept = json.loads(t["payload"])["accept"]
                self.assertIn(accept["type"], verifier_main.ACCEPT_TYPES)
                ex = db.execute("SELECT criterion_sha256 FROM executions WHERE task_id=?", (t["id"],)).fetchone()
                self.assertEqual(ex["criterion_sha256"], lequtis.seal(accept))
                sealed_now.append(ex["criterion_sha256"])
                seen.add(accept["type"])
        # FINDING (system 6, disclosed): system 6 added the log: (memory_equals, episodic) and
        # forget: (memory_forgotten, red) actions. This loop runs only the three system 3
        # goals, so the equality becomes a subset check; every criterion seen is implemented.
        self.assertTrue(seen <= set(verifier_main.ACCEPT_TYPES))
        self.assertEqual(sealed, sorted(sealed_now))

    def test_a2_action_registry_has_parse_act_and_accept_for_each_action(self):
        # FINDING (system 6, disclosed): log and forget are registered by system 6.
        self.assertEqual(set(lequtis.ACTIONS), {"remember", "note", "recall", "log", "forget"})
        for name, spec in lequtis.ACTIONS.items():
            self.assertEqual(set(spec), {"parse", "act", "accept"}, name)
            for part in ("parse", "act", "accept"):
                self.assertTrue(callable(spec[part]), (name, part))

    def test_a2_unknown_criterion_type_is_rejected_by_the_verifier(self):
        # FINDING (system 6, disclosed): memory_forgotten is the forget: criterion.
        self.assertEqual(verifier_main.ACCEPT_TYPES, {"memory_equals", "note_equals", "memory_present", "memory_forgotten"})

    # ---- A3: rejection leaves nothing, goal back to open, capped by attempts ----

    def test_a3_rejected_note_leaves_nothing(self):
        lequtis.init()
        g = lequtis.add_goal("note ideas: something clever")
        with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self._count("memory_staging"), 0)
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(self._goal_status(g["id"]), "open")
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_a3_rejected_recall_leaves_memory_unchanged(self):
        lequtis.init()
        lequtis.add_goal("remember: known")
        lequtis.run_once()
        g = lequtis.add_goal("recall: known")
        with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self._count("memory"), 1)
        self.assertEqual(self._count("memory_staging"), 0)
        self.assertEqual(self._goal_status(g["id"]), "open")

    def test_a3_attempt_cap_parks_a_goal_after_max_rejections(self):
        lequtis.init()
        g = lequtis.add_goal("remember: alpha")
        with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
            r1 = lequtis.run_once()
            self.assertEqual(self._goal_status(g["id"]), "open")
            r2 = lequtis.run_once()
            self.assertEqual(self._goal_status(g["id"]), "open")
            r3 = lequtis.run_once()
        self.assertEqual((r1["status"], r2["status"], r3["status"]), ("failed", "failed", "failed"))
        self.assertEqual(self._goal_status(g["id"]), "parked")
        self.assertEqual(lequtis.run_once()["status"], "idle")
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(self._count("memory_staging"), 0)
        fails = self._events("execution.failed")
        self.assertEqual([f["attempts"] for f in fails], [1, 2, 3])
        self.assertEqual([f["goal_status"] for f in fails], ["open", "open", "parked"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- A4: sealed criterion; rewritten payload and artifact are rejected ----

    def test_a4_note_criterion_cannot_be_rewritten_to_match_bad_work(self):
        lequtis.init()
        lequtis.add_goal("note shopping: buy milk")
        real = lequtis._verify

        def attack(exec_id, challenge):
            with lequtis.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                t = db.execute("SELECT * FROM tasks WHERE action='note'").fetchone()
                p = json.loads(t["payload"])
                p["accept"]["text"] = "EVIL"
                db.execute("UPDATE tasks SET payload=? WHERE id=?", (json.dumps(p), t["id"]))
                db.execute("UPDATE memory_staging SET content='EVIL' WHERE execution_id=?", (exec_id,))
                db.execute("COMMIT")
            for f in lequtis.artifact_root().iterdir():
                d = json.loads(f.read_text())
                d["content"] = "EVIL"
                f.write_text(json.dumps(d))
            return real(exec_id, challenge)

        with mock.patch.object(lequtis, "_verify", side_effect=attack):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("criterion_seal_mismatch", r["reason"])
        self.assertIn("criterion_event_mismatch", r["reason"])
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(self._count("memory_staging"), 0)

    def test_a4_note_kind_is_checked_against_the_seal(self):
        lequtis.init()
        lequtis.add_goal("note shopping: buy milk")
        real = lequtis._verify

        def tamper(exec_id, challenge):
            with lequtis.connect() as db:
                db.execute("UPDATE memory_staging SET kind='semantic' WHERE execution_id=?", (exec_id,))
            return real(exec_id, challenge)

        with mock.patch.object(lequtis, "_verify", side_effect=tamper):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("memory_kind_mismatch", r["reason"])
        self.assertEqual(self._count("memory"), 0)

    def test_a4_recall_artifact_cannot_invent_a_memory(self):
        lequtis.init()
        lequtis.add_goal("remember: known")
        lequtis.run_once()
        g = lequtis.add_goal("recall: known")
        real = lequtis._verify

        def tamper(exec_id, challenge):
            with lequtis.connect() as db:
                corr = db.execute("SELECT correlation_id FROM executions WHERE id=?", (exec_id,)).fetchone()[0]
            f = lequtis.artifact_root() / (corr + ".json")
            d = json.loads(f.read_text())
            d["memory_ids"] = ["forged"]
            f.write_text(json.dumps(d))
            return real(exec_id, challenge)

        with mock.patch.object(lequtis, "_verify", side_effect=tamper):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("artifact_memory_ids_mismatch", r["reason"])
        self.assertEqual(self._goal_status(g["id"]), "open")

    # ---- A5: no external side effect without the approval gate ----

    def test_a5_external_verbs_are_refused_before_any_act(self):
        lequtis.init()
        for goal in EXTERNAL_GOALS:
            g = lequtis.add_goal(goal, key="ext:" + goal)
            r = lequtis.run_once()
            self.assertEqual(r["status"], "failed", goal)
            self.assertEqual(r["reason"], "unsupported_action", goal)
            self.assertEqual(self._goal_status(g["id"]), "parked", goal)
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(self._count("memory_staging"), 0)
        self.assertFalse(lequtis.artifact_root().exists())
        refused = [f for f in self._events("execution.failed") if f.get("refused") == "external_side_effect"]
        self.assertEqual(len(refused), len(EXTERNAL_GOALS))
        verbs = {f["verb"] for f in refused}
        for v in ("send", "buy", "call", "post", "delete", "pay", "order", "email", "publish", "transfer",
                  "book", "subscribe", "deploy", "upload"):
            self.assertIn(v, verbs)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_a5_external_words_inside_a_local_action_are_only_text(self):
        lequtis.init()
        lequtis.add_goal("remember: send the invoice to bob on friday")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        self.assertEqual(self._count("memory"), 1)

    def test_a5_no_registered_action_is_classified_external(self):
        for name in lequtis.ACTIONS:
            self.assertNotIn(name, lequtis.EXTERNAL_VERBS)

    # ---- parse refuses malformed goals rather than guessing ----

    def test_malformed_note_is_parked_not_guessed(self):
        lequtis.init()
        for title in ("note: no label", "note Bad!: x", "note shopping:", "note shopping:   "):
            lequtis.add_goal(title, key="bad:" + title)
            r = lequtis.run_once()
            self.assertEqual(r["status"], "failed", title)
            self.assertEqual(r["reason"], "unsupported_action", title)
        self.assertEqual(self._count("memory"), 0)


if __name__ == "__main__":
    unittest.main()
