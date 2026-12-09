"""Step 1 of the bot team plan: her nightly question reaches Alan's phone,
and his one-tap answer reaches her memory.

Everything runs on a disposable database. The Hermes plugin is loaded from
the repo with fake gateway sources, and its kernel call is pointed at the
disposable database, so nothing here touches the live server.
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "core" / "lequtis.py"
PLUGIN = ROOT / "runtime" / "hermes-plugins" / "lequtis-approval" / "__init__.py"
DELIVERY = ROOT / "runtime" / "hermes-cron" / "lequtis_question.sh"

ALAN = "123456789"  # a made-up Telegram id


def load_plugin():
    spec = importlib.util.spec_from_file_location("lequtis_approval_plugin", PLUGIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def source(user=ALAN, chat=None, chat_type="dm", is_bot=False, relayed=False, platform="telegram", mid="555"):
    return SimpleNamespace(
        platform=SimpleNamespace(value=platform),
        chat_type=chat_type,
        is_bot=is_bot,
        delivered_via_upstream_relay=relayed,
        user_id=user,
        chat_id=chat if chat is not None else user,
        message_id=mid,
    )


class PhoneQuestionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "disposable.db"
        self.env = os.environ.copy()
        self.env.pop("LEQUTIS_STATE", None)
        self.env["LEQUTIS_DB"] = str(self.db)
        self.env["LEQUTIS_ARTIFACT_ROOT"] = str(Path(self.temp.name) / "artifacts")
        self.env["LEQUTIS_WORKER"] = "deterministic"

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, str(CLI), *args], env=self.env, text=True, capture_output=True
        )
        self.assertEqual(result.returncode, expected, msg=f"{args}\n{result.stdout}\n{result.stderr}")
        return result

    def events(self, event_type):
        with closing(sqlite3.connect(self.db)) as db:
            return [json.loads(p) for (p,) in db.execute(
                "SELECT payload FROM events WHERE event_type=? ORDER BY seq", (event_type,))]

    def night_with_question(self):
        """Night of the 9th, skip the 10th: the 11th asks about the missed night."""
        self.cli("nightly", "2026-12-09")
        self.cli("nightly", "2026-12-11")

    # -- Delivery (11:00) ----------------------------------------------------

    def test_nothing_is_sent_when_there_is_no_report(self):
        self.assertEqual(self.cli("question", "--today", "2026-12-11").stdout, "")

    def test_nothing_is_sent_on_a_night_with_no_question(self):
        self.cli("nightly", "2026-12-09")
        self.assertEqual(self.cli("question", "--today", "2026-12-09").stdout, "")

    def test_todays_question_becomes_one_short_message_with_three_taps(self):
        self.night_with_question()
        msg = self.cli("question", "--today", "2026-12-11").stdout
        self.assertIn("LeQutis nightly check 2026-12-11", msg)
        self.assertIn("Last night's review is missing", msg)
        self.assertIn("/lq_yes", msg)
        self.assertIn("/lq_no", msg)
        self.assertIn("/lq_later", msg)
        self.assertLessEqual(len(msg.splitlines()), 7)

    def test_yesterdays_question_is_never_sent_again(self):
        self.night_with_question()
        self.assertEqual(self.cli("question", "--today", "2026-12-12").stdout, "")

    # -- Answer (Alan's tap) -------------------------------------------------

    def test_a_tap_answers_the_open_question_and_is_audited(self):
        self.night_with_question()
        out = json.loads(self.cli(
            "answer-open", "no", "telegram", "telegram:msg:42", "--today", "2026-12-11").stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(out["code"], "missed_nights")
        self.assertEqual(out["verdict"], "no")
        answers = self.events("alan.answer")
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["message_id"], "telegram:msg:42")
        self.assertEqual(answers[0]["source"], "telegram")
        verify = json.loads(self.cli("verify-events").stdout)
        self.assertTrue(verify["valid"], verify)

    def test_the_answer_can_still_be_given_the_next_morning(self):
        self.night_with_question()
        out = json.loads(self.cli("answer-open", "later", "telegram", "m", "--today", "2026-12-12").stdout)
        self.assertTrue(out["ok"])

    def test_an_old_question_cannot_be_answered(self):
        self.night_with_question()
        out = json.loads(self.cli(
            "answer-open", "yes", "telegram", "m", "--today", "2026-12-13", expected=1).stdout)
        self.assertEqual(out, {"ok": False, "reason": "no_open_question"})
        self.assertEqual(self.events("alan.answer"), [])

    def test_a_bad_verdict_stores_nothing(self):
        self.night_with_question()
        out = json.loads(self.cli(
            "answer-open", "maybe", "telegram", "m", "--today", "2026-12-11", expected=1).stdout)
        self.assertEqual(out["reason"], "bad_verdict")
        self.assertEqual(self.events("alan.answer"), [])

    def test_a_double_tap_stores_one_answer(self):
        self.night_with_question()
        first = json.loads(self.cli("answer-open", "yes", "telegram", "telegram:msg:1", "--today", "2026-12-11").stdout)
        again = json.loads(self.cli("answer-open", "yes", "telegram", "telegram:msg:2", "--today", "2026-12-11").stdout)
        self.assertTrue(again["ok"])
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["memory_id"], first["memory_id"])
        self.assertEqual(len(self.events("alan.answer")), 1)
        with closing(sqlite3.connect(self.db)) as db:
            (n,) = db.execute("SELECT count(*) FROM memory WHERE kind='alan_answer'").fetchone()
        self.assertEqual(n, 1)

    def test_a_changed_mind_is_stored_and_the_newest_answer_wins(self):
        self.night_with_question()
        self.cli("answer-open", "yes", "telegram", "a", "--today", "2026-12-11")
        out = json.loads(self.cli("answer-open", "no", "telegram", "b", "--today", "2026-12-11").stdout)
        self.assertNotIn("duplicate", out)
        self.assertEqual([a["verdict"] for a in self.events("alan.answer")], ["yes", "no"])
        self.cli("nightly", "2026-12-13")
        doc = json.loads((self.db.parent / "nightly" / "2026-12-13.json").read_text(encoding="utf-8"))
        self.assertEqual([s["code"] for s in doc["suppressed"]], ["missed_nights"])

    def test_the_decision_and_its_receipt_are_still_there_later(self):
        self.night_with_question()
        out = json.loads(self.cli("answer-open", "no", "telegram", "telegram:msg:9", "--today", "2026-12-11").stdout)
        with closing(sqlite3.connect(self.db)) as db:
            (content,) = db.execute("SELECT content FROM memory WHERE id=?", (out["memory_id"],)).fetchone()
        stored = json.loads(content)
        self.assertEqual((stored["verdict"], stored["message_id"]), ("no", "telegram:msg:9"))
        self.assertEqual(stored["sha256"], out["sha256"])
        self.assertTrue(json.loads(self.cli("verify-events").stdout)["valid"])

    def test_the_tap_changes_the_next_nights_question(self):
        self.night_with_question()
        self.cli("answer-open", "no", "telegram", "m", "--today", "2026-12-11")
        self.cli("nightly", "2026-12-13")  # the 12th is missed too
        doc = json.loads((self.db.parent / "nightly" / "2026-12-13.json").read_text(encoding="utf-8"))
        self.assertIsNone(doc["question"])
        self.assertEqual([s["code"] for s in doc["suppressed"]], ["missed_nights"])

    # -- The Hermes plugin -----------------------------------------------------

    def plugin_against_disposable_db(self):
        mod = load_plugin()
        mod.LEQUTIS_PY = sys.executable
        mod.LEQUTIS_CLI = str(CLI)
        mod.LEQUTIS_ENV = {"LEQUTIS_ROOT": str(ROOT)}
        return mod

    def test_plugin_registers_the_three_answers_and_keeps_the_old_commands(self):
        mod = load_plugin()
        names = []
        mod.register(SimpleNamespace(register_command=lambda name, fn, **kw: names.append(name)))
        for name in ("lq-approve", "lq-reject", "lq-pending", "lq-yes", "lq-no", "lq-later", "lq-question"):
            self.assertIn(name, names)

    def test_plugin_tap_from_alan_is_stored(self):
        self.night_with_question()
        mod = self.plugin_against_disposable_db()
        with mock.patch.dict(os.environ, {**self.env, "TELEGRAM_ALLOWED_USERS": ALAN}, clear=True), \
                mock.patch.object(mod, "_run_lequtis", wraps=lambda args: self._kernel(mod, args)):
            reply = mod._yes("", source=source())
        self.assertIn("Noted: YES", reply, reply)
        answers = self.events("alan.answer")
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["verdict"], "yes")
        self.assertEqual(answers[0]["message_id"], "telegram:msg:555")

    def test_plugin_double_tap_says_already_noted(self):
        self.night_with_question()
        mod = self.plugin_against_disposable_db()
        with mock.patch.dict(os.environ, {**self.env, "TELEGRAM_ALLOWED_USERS": ALAN}, clear=True), \
                mock.patch.object(mod, "_run_lequtis", wraps=lambda args: self._kernel(mod, args)):
            mod._yes("", source=source(mid="1"))
            reply = mod._yes("", source=source(mid="2"))
        self.assertIn("Already noted: YES", reply, reply)
        self.assertEqual(len(self.events("alan.answer")), 1)

    def _kernel(self, mod, args):
        """The plugin's kernel call, pinned to the question's day for the test."""
        if args and args[0] == "answer-open":
            args = [*args, "--today", "2026-12-11"]
        proc = subprocess.run([sys.executable, str(CLI), *args], env=self.env, text=True, capture_output=True)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_plugin_refuses_anyone_who_is_not_alan(self):
        self.night_with_question()
        mod = self.plugin_against_disposable_db()
        cases = {
            "sender_not_allowlisted": source(user="111"),
            "not_direct_chat": source(chat_type="group"),
            "bot_sender": source(is_bot=True),
            "relayed": source(relayed=True),
            "not_own_dm": source(chat="999"),
            "platform_not_allowed": source(platform="discord"),
        }
        with mock.patch.dict(os.environ, {"TELEGRAM_ALLOWED_USERS": ALAN}, clear=False), \
                mock.patch.object(mod, "_run_lequtis") as kernel:
            for reason, src in cases.items():
                reply = mod._no("", source=src)
                self.assertIn("refused", reply)
                self.assertIn(reason, reply)
            kernel.assert_not_called()
        self.assertEqual(self.events("alan.answer"), [])

    def test_plugin_says_so_when_nothing_is_open(self):
        mod = self.plugin_against_disposable_db()
        with mock.patch.dict(os.environ, {"TELEGRAM_ALLOWED_USERS": ALAN}, clear=False), \
                mock.patch.object(mod, "_run_lequtis", return_value={"ok": False, "reason": "no_open_question"}):
            self.assertIn("no open question", mod._later("", source=source()))

    def test_plugin_survives_an_unreachable_kernel(self):
        mod = load_plugin()
        mod.LEQUTIS_PY = "/nonexistent/python"
        self.assertEqual(mod._run_lequtis(["question", "--json"])["reason"], "kernel_unreachable")

    def test_delivery_script_uses_her_canonical_memory(self):
        text = DELIVERY.read_text(encoding="utf-8")
        self.assertIn("LEQUTIS_STATE=/var/lib/lequtis", text)
        self.assertIn("lequtis.py question", text)
        self.assertTrue(os.access(DELIVERY, os.X_OK))


if __name__ == "__main__":
    unittest.main()
