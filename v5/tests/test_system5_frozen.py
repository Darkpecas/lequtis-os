"""Frozen system 5 acceptance tests G1-G12, DESIGN.md section "System 5 acceptance tests
G1-G12 (FROZEN before the system 5 build)", lines 347-395 at Q's commit 38f1932
(section sha256 c8618d53f85e2d27425f1f7ae8e4150dc1337a893adbf696149488631b02e09d, unchanged
at 32d4940). Written by Kimi K3 from Q's frozen text. The G9 reading and the pr_gate JSON
shape come from Q's ruling in DESIGN.md section 5.1a (commit 32d4940, 17:40 UTC):
  - no schema bump: SCHEMA_REVISION stays lequtis-os-kernel-5.6; a real v5.6 state dir
    opened by system 5 code is accepted as-is, verify ok, every event intact, anchor
    consistent, no schema.migrated appended;
  - pr_gate payload {"reviewer", "review_commit", "head_sha", "merged",
    "required_checks": [...], "checks": {name: conclusion}}; exit 0 with {"ok": true} only
    if reviewer is Oracle, Chief of Staff or Alan, review_commit == head_sha, every required
    check is "success" and merged is false; otherwise exit 1 {"ok": false, "reason": ...},
    stale_review on a commit mismatch.
Conventions the frozen text leaves to the test file, disclosed to the group before the
first run: the reopen command is tried on core/operator_tool.py and, if that prints usage,
on core/lequtis.py; G1's source check parses core/lequtis.py with ast and looks at the
table name of each SQL write plus each sqlite3.connect argument (a plain text match on
"approval" would hit INSERT INTO executions(... approval_id ...)); G12 skips DESIGN.md and
the two frozen test files whose own text names the machine path it forbids
(tests/test_system4_followup_frozen.py, c06adbc5...2e7459, and this file). Any change to
this file after its sha256 is posted is a logged FINDING.
FINDING 2 (Q ruling 28 Dec 18:07 UTC): after Oracle's probe of 7cf922f found the anchor
downgrade bypass, G3b was added at the end of the class: identity row flipped to off +
mac stripped with the key set -> anchor_unauthenticated; forged chain with no chained
anchor.signing event -> anchor_unauthenticated. No existing test changed.
FINDING 4 (Q ruling 28 Dec 18:07 UTC, system 6): G9's original system 5 text ("a real v5.6
state dir opened by system 5 code is accepted as-is ... no schema.migrated appended") is
replaced by the system 6 ruling: the 20 events are an unchanged prefix, exactly one
schema.migrated 5.6 -> 5.7 (additive), anchor consistent, verify ok. The original text is
kept as the system 5 record in docs/system6_notes.md. No other test changed."""
import ast
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402

APPROVER = "uid:4242:approver"
FORCED_REJECT = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}
HEX = set("0123456789abcdef")


def _register(name, risk):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    lequtis.ACTION_RISK[name] = risk


class FrozenSystem5Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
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
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        self.tmp.cleanup()

    # ---- helpers -------------------------------------------------------------
    def _count(self, table, where="1=1", args=()):
        with lequtis.connect() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]

    def _goal(self, gid):
        with lequtis.connect() as db:
            return dict(db.execute("SELECT * FROM agenda WHERE id=?", (gid,)).fetchone())

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[0] == etype]

    def _approvals(self):
        p = lequtis.approvals_path()
        if not p.exists():
            return []
        conn = sqlite3.connect(str(p))
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY created, id")]
        finally:
            conn.close()

    def _approve(self, gid, principal=APPROVER):
        return operator_tool.record_approval(gid, "approved for the test", principal=principal, by="alan-test")

    def _anchor_json(self):
        return json.loads(lequtis.anchor_path().read_text())

    def _write_anchor_json(self, obj):
        lequtis.anchor_path().write_text(json.dumps(obj, sort_keys=True) + "\n")

    def _flip_hex(self, s):
        self.assertTrue(s and all(c in HEX for c in s), f"not hex: {s!r}")
        return ("0" if s[0] != "0" else "1") + s[1:]

    def _signed_state(self):
        """A fresh state dir with an anchor key outside it and one signed green run."""
        sd = tempfile.TemporaryDirectory()
        self.addCleanup(sd.cleanup)
        kd = tempfile.TemporaryDirectory()
        self.addCleanup(kd.cleanup)
        key = Path(kd.name) / "anchor.key"
        key.write_bytes(os.urandom(32).hex().encode())
        os.environ["LEQUTIS_STATE"] = sd.name
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(key)
        lequtis.init()
        g = lequtis.add_goal("remember: signed goal")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        return Path(sd.name), key

    def _cli(self, args, env):
        return subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), *args],
                              env=env, capture_output=True, text=True, timeout=60)

    def _reopen(self, args):
        """reopen <agenda_id> ... on the operator CLI; if that tool has no reopen command
        (usage, exit 2) the kernel CLI is tried."""
        env = dict(os.environ)
        env.pop("LEQUTIS_APPROVALS", None)
        last = None
        for script in ("operator_tool.py", "lequtis.py"):
            p = subprocess.run([sys.executable, str(ROOT / "core" / script), "reopen", *args],
                               env=env, capture_output=True, text=True, timeout=60)
            last = p
            if p.returncode != 2:
                return p
        return last

    def _park(self, gid, times):
        with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
            for _ in range(times):
                r = lequtis.run_once()
        return r

    # ---- G1 ------------------------------------------------------------------
    def test_g1_kernel_source_has_no_write_path_to_the_store(self):
        src = (ROOT / "core" / "lequtis.py").read_text()
        self.assertIsNone(re.search(r"\bATTACH\b", src), "kernel source must not ATTACH the store")
        write = re.compile(r"(?i)\b(?:insert\s+(?:or\s+\w+\s+)?into|replace\s+into|update|delete\s+from|alter\s+table|drop\s+table)\s+"
                           r"(?:if\s+(?:not\s+)?exists\s+)?[\"'`\[]?([A-Za-z_][\w.]*)")
        for m in write.finditer(src):
            table = m.group(1).lower()
            self.assertFalse(table == "approvals" or table.endswith(".approvals") or table.startswith("appr."),
                             f"kernel source writes to the approvals store: {m.group(0)!r}")
        tree = ast.parse(src)
        ro = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "connect" \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "sqlite3":
                arg = node.args[0] if node.args else None
                text = ast.get_source_segment(src, arg) or ""
                if "mode=ro" in text:
                    ro += 1
                else:
                    self.assertNotIn("approv", text.lower(), f"sqlite3.connect without mode=ro on the store: {text}")
        self.assertGreaterEqual(ro, 1, "run_once must open approvals.db through a mode=ro URI")

    def test_g1_absent_store_fails_closed(self):
        g = lequtis.add_goal("amber: send the report")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertFalse(lequtis.approvals_path().exists(), "the kernel must never create the store")
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(lequtis.run_once()["status"], "idle")
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)

    def test_g1_read_only_store_still_claims_and_succeeds(self):
        self.assertNotEqual(os.geteuid(), 0, "G1 needs a non-root uid: 0444 does not restrain root")
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        os.chmod(lequtis.approvals_path(), 0o444)
        try:
            r = lequtis.run_once()
        finally:
            os.chmod(lequtis.approvals_path(), 0o600)
        self.assertEqual(r["status"], "succeeded")
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone()
        self.assertEqual(ex["approval_id"], rec["approval_id"])
        self.assertIsNone(self._approvals()[0]["consumed_execution_id"])
        self.assertEqual(len(self._events("approval.consumed")), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- G2 ------------------------------------------------------------------
    def test_g2_store_file_is_0600_and_parent_not_world_writable(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        p = lequtis.approvals_path()
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        self.assertEqual(p.parent.stat().st_mode & 0o002, 0, "store parent directory is world-writable")

    def test_g2_symlink_store_path_is_refused(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        # (a) symlink to a target that does not exist yet: nothing may be created through it
        target = Path(self.tmp.name) / "real-store-a.db"
        link = Path(self.tmp.name) / "link-a.db"
        os.symlink(target, link)
        os.environ["LEQUTIS_APPROVALS"] = str(link)
        with self.assertRaises(SystemExit):
            self._approve(g["id"])
        self.assertFalse(target.exists(), "approve wrote through a symlinked store path")
        # (b) symlink to an existing file: the file must be left alone
        target_b = Path(self.tmp.name) / "real-store-b.db"
        target_b.write_bytes(b"do not touch\n")
        link_b = Path(self.tmp.name) / "link-b.db"
        os.symlink(target_b, link_b)
        os.environ["LEQUTIS_APPROVALS"] = str(link_b)
        with self.assertRaises(SystemExit):
            self._approve(g["id"])
        self.assertEqual(target_b.read_bytes(), b"do not touch\n")
        os.environ.pop("LEQUTIS_APPROVALS", None)
        self.assertEqual(self._events("approval.recorded"), [])

    # ---- G3 ------------------------------------------------------------------
    def test_g3_signed_anchor_has_mac_and_verifies_authenticated(self):
        state, key = self._signed_state()
        anchor = self._anchor_json()
        self.assertIn("mac", anchor, "signed anchor carries no mac")
        self.assertEqual(len(anchor["mac"]), 64)
        self.assertTrue(all(c in HEX for c in anchor["mac"]))
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v.get("anchor_authenticated"), True)
        self.assertTrue(key.exists())

    def test_g3_flipped_tip_or_mac_is_anchor_mac_mismatch(self):
        state, key = self._signed_state()
        anchor = self._anchor_json()
        tampered = dict(anchor, tip=self._flip_hex(anchor["tip"]))
        self._write_anchor_json(tampered)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v.get("reason"), "anchor_mac_mismatch", v)
        tampered = dict(anchor, mac=self._flip_hex(anchor["mac"]))
        self._write_anchor_json(tampered)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v.get("reason"), "anchor_mac_mismatch", v)

    def test_g3_deleted_mac_with_key_set_is_anchor_unauthenticated(self):
        state, key = self._signed_state()
        anchor = self._anchor_json()
        anchor.pop("mac", None)
        self._write_anchor_json(anchor)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v.get("reason"), "anchor_unauthenticated", v)

    def test_g3_key_env_removed_on_signing_state_is_anchor_unauthenticated(self):
        state, key = self._signed_state()
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v.get("reason"), "anchor_unauthenticated", v)

    def test_g3_key_file_inside_state_dir_is_refused_and_no_anchor_written(self):
        sd = tempfile.TemporaryDirectory()
        self.addCleanup(sd.cleanup)
        inside = Path(sd.name) / "anchor.key"
        inside.write_bytes(os.urandom(32).hex().encode())
        os.environ["LEQUTIS_STATE"] = sd.name
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(inside)
        with self.assertRaises(SystemExit) as cm:
            lequtis.init()
        self.assertIn("key", str(cm.exception).lower())
        self.assertFalse(lequtis.anchor_path().exists(), "an anchor was written with a key inside the state dir")

    # ---- G4 ------------------------------------------------------------------
    def test_g4_anchor_signing_off_is_an_operator_decision(self):
        state, key = self._signed_state()
        env_key = dict(os.environ, LEQUTIS_STATE=str(state), LEQUTIS_ANCHOR_KEY_FILE=str(key))
        env_nokey = {k: v for k, v in env_key.items() if k != "LEQUTIS_ANCHOR_KEY_FILE"}
        # refused without the operator flag
        p = self._cli(["anchor-signing", "off", "--reason", "no flag"], env_key)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout).get("reason"), "operator_decision_required")
        # refused without a reason
        p = self._cli(["anchor-signing", "off", "--operator"], env_key)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout).get("reason"), "operator_decision_required")
        # refused with a blank reason
        p = self._cli(["anchor-signing", "off", "--operator", "--reason", "   "], env_key)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout).get("reason"), "operator_decision_required")
        self.assertEqual(self._events("anchor.signing"), [])
        self.assertTrue(lequtis.verify_chain()["ok"])
        # the key is gone: the signed state is refused until the operator turns signing off
        os.environ["LEQUTIS_STATE"] = str(state)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        self.assertEqual(lequtis.verify_chain().get("reason"), "anchor_unauthenticated")
        reason_text = "operator accepts an unsigned anchor on this host"
        p = self._cli(["anchor-signing", "off", "--operator", "--reason", reason_text], env_nokey)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIs(json.loads(p.stdout).get("ok"), True)
        ev = self._events("anchor.signing")
        self.assertEqual(len(ev), 1, ev)
        self.assertEqual(ev[0][1].get("operator_reason"), reason_text)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v.get("anchor_authenticated"), False)

    # ---- G5 ------------------------------------------------------------------
    def test_g5_reanchor_refuses_an_unauthenticated_anchor_when_signing_is_on(self):
        state, key = self._signed_state()
        saved = self._anchor_json()
        # (a) mac deleted, key still set
        a = dict(saved)
        a.pop("mac", None)
        self._write_anchor_json(a)
        r = lequtis.reanchor(operator=True, reason="try to bless an unsigned anchor")
        self.assertFalse(r["ok"], r)
        self.assertIn(r.get("reason"), ("anchor_unauthenticated", "anchor_mac_mismatch"), r)
        self.assertFalse(lequtis.verify_chain()["ok"])
        # (b) mac flipped
        a = dict(saved, mac=self._flip_hex(saved["mac"]))
        self._write_anchor_json(a)
        r = lequtis.reanchor(operator=True, reason="try to bless a forged mac")
        self.assertFalse(r["ok"], r)
        self.assertIn(r.get("reason"), ("anchor_unauthenticated", "anchor_mac_mismatch"), r)
        self.assertFalse(lequtis.verify_chain()["ok"])
        # (c) key removed while signing is recorded on
        self._write_anchor_json(saved)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        r = lequtis.reanchor(operator=True, reason="try without the key")
        self.assertFalse(r["ok"], r)
        self.assertEqual(r.get("reason"), "anchor_unauthenticated", r)
        self.assertFalse(lequtis.verify_chain()["ok"])

    # ---- G6 / G7 -------------------------------------------------------------
    def _gate(self, payload):
        tool = ROOT / "tools" / "pr_gate.py"
        self.assertTrue(tool.is_file(), "tools/pr_gate.py is missing")
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "pr.json"
        f.write_text(payload if isinstance(payload, str) else json.dumps(payload))
        p = subprocess.run([sys.executable, str(tool), str(f)], capture_output=True, text=True, timeout=60)
        obj = None
        try:
            obj = json.loads(p.stdout)
        except Exception:  # noqa: BLE001
            pass
        return p, obj

    def _good_pr(self, **over):
        pr = {"reviewer": "Oracle", "review_commit": "a" * 40, "head_sha": "a" * 40, "merged": False,
              "required_checks": ["suite", "verify"], "checks": {"suite": "success", "verify": "success"}}
        pr.update(over)
        return pr

    def test_g6_pr_gate_refusals(self):
        cases = {}
        cases["unlisted reviewer"] = self._good_pr(reviewer="Mallory")
        cases["Q as reviewer"] = self._good_pr(reviewer="Q")
        cases["stale review"] = self._good_pr(review_commit="b" * 40)
        cases["red check"] = self._good_pr(checks={"suite": "success", "verify": "failure"})
        cases["missing check"] = self._good_pr(required_checks=["suite", "verify", "lint"])
        cases["merged PR"] = self._good_pr(merged=True)
        pr = self._good_pr()
        pr.pop("head_sha")
        cases["missing field"] = pr
        cases["malformed JSON"] = "{not json"
        for name, payload in cases.items():
            with self.subTest(name):
                p, obj = self._gate(payload)
                self.assertEqual(p.returncode, 1, f"{name}: exit {p.returncode}; {p.stdout} {p.stderr}")
                self.assertNotIn("Traceback", p.stdout + p.stderr, name)
                self.assertIsInstance(obj, dict, f"{name}: no JSON reason on stdout: {p.stdout!r}")
                self.assertIs(obj.get("ok"), False, name)
                self.assertIsInstance(obj.get("reason"), str, name)
                self.assertTrue(obj["reason"].strip(), name)
        p, obj = self._gate(cases["stale review"])
        self.assertEqual(obj.get("reason"), "stale_review")

    def test_g7_pr_gate_pass_and_it_says_it_is_a_checklist_helper(self):
        tool = ROOT / "tools" / "pr_gate.py"
        self.assertTrue(tool.is_file(), "tools/pr_gate.py is missing")
        for reviewer in ("Oracle", "Chief of Staff", "Alan"):
            with self.subTest(reviewer):
                p, obj = self._gate(self._good_pr(reviewer=reviewer))
                self.assertEqual(p.returncode, 0, f"{reviewer}: {p.stdout} {p.stderr}")
                self.assertNotIn("Traceback", p.stdout + p.stderr)
                self.assertIs(obj.get("ok"), True)
        h = subprocess.run([sys.executable, str(tool), "--help"], capture_output=True, text=True, timeout=60)
        self.assertEqual(h.returncode, 0, h.stderr)
        help_text = (h.stdout + h.stderr).lower()
        self.assertIn("checklist", help_text)
        self.assertIn("not a lock", help_text)
        doc = (ast.get_docstring(ast.parse(tool.read_text())) or "").lower()
        self.assertIn("checklist", doc)
        self.assertIn("not a lock", doc)

    # ---- G8 ------------------------------------------------------------------
    def test_g8_reopen_parked_goal_runs_again(self):
        g = lequtis.add_goal("remember: parked then reopened")
        r = self._park(g["id"], 3)
        self.assertEqual(self._goal(g["id"])["status"], "parked")
        self.assertEqual(lequtis.run_once()["status"], "idle")
        p = self._reopen([g["id"], "--operator", "--reason", "operator retry after fixing the cause"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self._goal(g["id"])["status"], "open")
        ev = self._events("goal.reopened")
        self.assertEqual(len(ev), 1, ev)
        payload = ev[0][1]
        self.assertEqual(payload.get("agenda_id"), g["id"])
        self.assertEqual(payload.get("previous_status"), "parked")
        self.assertEqual(payload.get("operator_reason"), "operator retry after fixing the cause")
        self.assertIn("ts", payload)
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertTrue(lequtis.verify_chain()["ok"], lequtis.verify_chain())

    def test_g8_reopen_refuses_non_parked_and_requires_operator(self):
        g = lequtis.add_goal("remember: open goal")
        p = self._reopen([g["id"], "--operator", "--reason", "x"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout).get("reason"), "not_parked")
        self.assertEqual(self._goal(g["id"])["status"], "open")
        # a completed goal is not parked either
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        p = self._reopen([g["id"], "--operator", "--reason", "x"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout).get("reason"), "not_parked")
        # a parked goal: no flag, no reason, blank reason
        g2 = lequtis.add_goal("remember: parked goal")
        self._park(g2["id"], 3)
        self.assertEqual(self._goal(g2["id"])["status"], "parked")
        for args in ([g2["id"], "--reason", "no flag"], [g2["id"], "--operator"], [g2["id"], "--operator", "--reason", "   "]):
            with self.subTest(args):
                p = self._reopen(args)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertEqual(json.loads(p.stdout).get("reason"), "operator_decision_required")
                self.assertEqual(self._goal(g2["id"])["status"], "parked")
        self.assertEqual(self._events("goal.reopened"), [])

    def test_g8_reopened_amber_goal_still_needs_a_fresh_approval(self):
        g = lequtis.add_goal("amber: send the report")
        self.assertEqual(lequtis.run_once()["status"], "awaiting_approval")
        for _ in range(3):
            self._approve(g["id"])
            with mock.patch.object(lequtis, "_verify", return_value=FORCED_REJECT):
                r = lequtis.run_once()
            self.assertEqual(r["status"], "failed")
        self.assertEqual(self._goal(g["id"])["status"], "parked")
        n_exec = self._count("executions", "agenda_id=?", (g["id"],))
        p = self._reopen([g["id"], "--operator", "--reason", "operator wants another look"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self._goal(g["id"])["status"], "open")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), n_exec,
                         "a reopened amber goal ran without a fresh approval")
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertTrue(lequtis.verify_chain()["ok"], lequtis.verify_chain())

    def test_g8_forged_goal_reopened_event_fails_verify(self):
        g = lequtis.add_goal("remember: forged reopen")
        self._park(g["id"], 3)
        lequtis.event("goal.reopened", {"agenda_id": g["id"], "previous_status": "parked",
                                        "operator_reason": "forged in the database", "ts": lequtis.now()})
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "reopen_not_operator", v)

    def test_g8_lowered_attempt_count_without_reopen_fails_verify(self):
        g = lequtis.add_goal("remember: attempt count")
        self._park(g["id"], 2)
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=? ORDER BY started LIMIT 1", (g["id"],)).fetchone()
        self.assertIsNotNone(ex)
        lequtis.event("execution.failed", {"execution_id": ex["id"], "reason": "forced", "correlation_id": ex["correlation_id"],
                                          "attempts": 1, "goal_status": "open"})
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "attempts_without_reopen", v)

    def test_g8_attempt_budget_restarts_after_reopen(self):
        g = lequtis.add_goal("remember: budget")
        self._park(g["id"], 3)
        self.assertEqual(self._goal(g["id"])["status"], "parked")
        p = self._reopen([g["id"], "--operator", "--reason", "new budget"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        r = self._park(g["id"], 1)
        self.assertEqual(r["goal_status"], "open")
        self.assertEqual(r["attempts"], 1)
        self.assertTrue(lequtis.verify_chain()["ok"], lequtis.verify_chain())
        r = self._park(g["id"], 2)
        self.assertEqual(r["goal_status"], "parked")
        self.assertEqual(r["attempts"], 3)
        self.assertTrue(lequtis.verify_chain()["ok"], lequtis.verify_chain())
        fails = [e[1]["attempts"] for e in self._events("execution.failed")[3:]]
        self.assertEqual(fails, [1, 2, 3])

    # ---- G9 (FINDING 4, Q ruling 28 Dec 18:07 UTC, system 6) --------------------
    # Original system 5 test (kept as the record in docs/system6_notes.md): "a real v5.6
    # state dir opened by system 5 code is accepted as-is: every event intact, anchor
    # consistent, no schema.migrated appended, revision stays 5.6". System 6 moves the schema
    # to 5.7, so per Q's ruling this test now checks the additive migration: the 20 events
    # are an unchanged prefix, exactly one schema.migrated 5.6 -> 5.7 (additive), anchor
    # consistent, verify ok.
    def test_g9_real_v56_state_dir_migrates_additively_to_57(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        data = base64.b64decode("".join(V56_STATE_FIXTURE_B64.split()))
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            tf.extractall(d.name, filter="data")
        os.environ["LEQUTIS_STATE"] = d.name
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        conn = sqlite3.connect(str(Path(d.name) / "lequtis.db"))
        conn.row_factory = sqlite3.Row
        before = [(r["event_id"], r["event_hash"], r["event_type"]) for r in conn.execute("SELECT * FROM events ORDER BY seq")]
        rev_before = conn.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0]
        conn.close()
        self.assertEqual(rev_before, "lequtis-os-kernel-5.6")
        self.assertEqual(len(before), 20)
        out = lequtis.init()
        self.assertTrue(out["ok"])
        with lequtis.connect() as db:
            after = [(r["event_id"], r["event_hash"], r["event_type"]) for r in db.execute("SELECT * FROM events ORDER BY seq")]
            rev_after = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0]
            mig = [json.loads(r["payload"]) for r in db.execute("SELECT payload FROM events WHERE event_type='schema.migrated' ORDER BY seq")]
        self.assertEqual(after[:20], before, "events were lost or rewritten")
        self.assertEqual(len(after), 21)
        self.assertEqual(after[20][2], "schema.migrated")
        self.assertEqual([(m["from"], m["to"], m["kind"]) for m in mig],
                         [("lequtis-os-kernel-5.6", "lequtis-os-kernel-5.7", "additive")])
        self.assertEqual(rev_after, "lequtis-os-kernel-5.7")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["events"], 21)
        anchor = json.loads((Path(d.name) / "anchor.json").read_text())
        self.assertEqual((anchor["events"], anchor["tip"]), (21, after[-1][1]), "anchor not consistent with the chain")
        s = lequtis.status()
        self.assertTrue(s["initialised"])
        self.assertTrue(s["chain"]["ok"])
        lequtis.add_goal("remember: added after system 5 opens the state dir")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertTrue(lequtis.verify_chain()["ok"])
    # ---- G10 -----------------------------------------------------------------
    def test_g10_full_suite_green(self):
        if os.environ.get("LEQUTIS_G10_CHILD"):
            self.skipTest("child run of the full suite")
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_STATE", "LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE")}
        env["LEQUTIS_G10_CHILD"] = "1"
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=600)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-3000:])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- G12 -----------------------------------------------------------------
    def test_g12_delivered_tree_is_clean(self):
        self.assertTrue((ROOT / "tests").is_dir() and any((ROOT / "tests").glob("test_*.py")))
        self.assertTrue((ROOT / "docs").is_dir() and any((ROOT / "docs").glob("*.md")))
        allowed = {ROOT / "DESIGN.md", ROOT / "tests" / "test_system4_followup_frozen.py", Path(__file__).resolve()}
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


    # ---- G3b (Q ruling 28 Dec 18:07 UTC, after Oracle's probe of 7cf922f) -----------
    def _downgrade_signed_state(self):
        """Oracle's repro: identity row to off by SQL (no event, no operator flag), mac
        stripped, chain rewritten with a forged payload and rehashed, anchor rewritten to
        match the rewritten chain (unsigned)."""
        with lequtis.connect() as db:
            db.execute("INSERT OR REPLACE INTO identity(key,value) VALUES('anchor_signing','off')")
            row = db.execute("SELECT * FROM events WHERE event_type='goal.created' ORDER BY seq LIMIT 1").fetchone()
            payload = json.loads(row["payload"])
            payload["title"] = "remember: forged payload"
            db.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(payload, sort_keys=True), row["seq"]))
            prev = lequtis.GENESIS
            for r in db.execute("SELECT * FROM events ORDER BY seq").fetchall():
                body = lequtis.canonical({"event_id": r["event_id"], "ts": r["ts"], "event_type": r["event_type"],
                                          "payload": json.loads(r["payload"])})
                h = hashlib.sha256((prev + body).encode()).hexdigest()
                db.execute("UPDATE events SET previous_hash=?, event_hash=? WHERE seq=?", (prev, h, r["seq"]))
                prev = h
            n = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        lequtis.anchor_path().write_text(json.dumps({"events": n, "tip": prev}, sort_keys=True) + "\n")

    def test_g3b_identity_off_and_mac_stripped_with_key_set_is_unauthenticated(self):
        state, key = self._signed_state()
        self._downgrade_signed_state()
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "anchor_unauthenticated", v)
        r = lequtis.reanchor(operator=True, reason="try to bless the downgraded anchor")
        self.assertFalse(r["ok"], r)
        self.assertEqual(r.get("reason"), "anchor_unauthenticated", r)

    def test_g3b_forged_chain_without_an_operator_signing_event_is_unauthenticated(self):
        state, key = self._signed_state()
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        # identity row flipped to off by SQL, mac stripped: no chained anchor.signing event
        with lequtis.connect() as db:
            db.execute("INSERT OR REPLACE INTO identity(key,value) VALUES('anchor_signing','off')")
        a = self._anchor_json()
        a.pop("mac", None)
        self._write_anchor_json(a)
        self.assertEqual(self._events("anchor.signing"), [])
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "anchor_unauthenticated", v)
        # the operator path writes the decision into the chain; only then is off honoured
        env_nokey = {k: val for k, val in os.environ.items() if k != "LEQUTIS_ANCHOR_KEY_FILE"}
        p = self._cli(["anchor-signing", "off", "--operator", "--reason", "key lost on this host"], env_nokey)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v.get("anchor_authenticated"), False)
        # chain says off, identity row disagrees: refused
        with lequtis.connect() as db:
            db.execute("UPDATE identity SET value='on' WHERE key='anchor_signing'")
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"], v)
        self.assertEqual(v.get("reason"), "anchor_unauthenticated", v)


V56_STATE_FIXTURE_B64 = """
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
278B6T7KGgC4AQA=
"""


if __name__ == "__main__":
    unittest.main()
