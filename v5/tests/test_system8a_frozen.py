"""Frozen system 8a acceptance tests S1-S5, DESIGN.md section "System 8a acceptance tests
S1-S5 (FROZEN before the system 8a build)", lines 556-595 at Q's docs base d1080e3
(section sha256 877cacb91f29652faca9a66792a2b90c274b664f0734f3e80dcbec7e53cfd706, frozen
at 2f93736 and unchanged since; section 5.3a notes at the same base). Written by Kimi K3
from Q's frozen text. Any change to this file after its sha256 is posted is a logged
FINDING.

Conventions the frozen text leaves to the test file, disclosed to the group before the
first run:
  - backup and restore are run as subprocesses of core/lequtis.py (the kernel CLI) with
    sys.executable and LEQUTIS_STATE naming the state dir; stdout must parse as exactly
    one JSON object and stderr must carry no Traceback. Exit 0 means ok true, exit 1
    means ok false with a reason token.
  - The amber goal in S2 is a test-only action `amber:` registered in ACTIONS exactly as
    the frozen system 4 and system 5 files do; the state is built in-process, the backup
    and restore commands run as subprocesses against it.
  - S2: the restore subprocess is run with LEQUTIS_STATE still naming the (deleted)
    original state dir, to show restore neither reads nor writes the live one; the
    original dir must not be recreated.
  - S2 signed variant: the key file sits in its own directory outside the state dir. A
    restore without the key is accepted either as exit 1 with reason
    anchor_unauthenticated, or as exit 0 followed by verify ok false with reason
    anchor_unauthenticated in the restored dir.
  - S3: tampering is done with sqlite3 directly on a copy of the backup db; in (b) and
    (c) manifest db_sha256 is recomputed over the final bytes of the tampered file.
  - S4: wrong well-formed values are a 64-zero hex string for the hashes and tip, and
    events + 1 for events.
  - S5: the full suite runs in a subprocess and the test skips inside a child run (as
    M11 and G10 do); the clean-tree scan uses the same patterns as G12 and M13.
Red first: on the system 6 r2b tip (c3eef29) this file fails or errors before any
system 8a implementation commit exists."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _register(name, risk):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    lequtis.ACTION_RISK[name] = risk


class FrozenSystem8aTests(unittest.TestCase):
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
    def _cli(self, *args, state=None, key=True):
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_APPROVALS", "LEQUTIS_M11_CHILD", "LEQUTIS_G10_CHILD", "LEQUTIS_S8A_CHILD")}
        env["LEQUTIS_STATE"] = str(state if state is not None else self.state)
        if not key:
            env.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py")] + [str(a) for a in args],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        try:
            payload = json.loads(p.stdout)
        except ValueError:
            self.fail("stdout is not one JSON object: %r (stderr %r)" % (p.stdout[:400], p.stderr[:400]))
        self.assertIsInstance(payload, dict)
        return p.returncode, payload

    def _run_goal(self, title, expect="succeeded"):
        g = lequtis.add_goal(title)
        r = lequtis.run_once()
        if expect is not None:
            self.assertEqual(r["status"], expect, r)
        return g, r

    def _good_backup_with_events(self, name):
        self._run_goal("remember: s8a first memory")
        self._run_goal("log: s8a second memory")
        backup = self.root / name
        rc, payload = self._cli("backup", "--to", backup)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        return backup

    def _edit_event_payload(self, db_file):
        conn = sqlite3.connect(str(db_file))
        try:
            row = conn.execute("SELECT seq, payload FROM events ORDER BY seq LIMIT 1").fetchone()
            body = json.loads(row[1])
            body["tampered"] = True
            conn.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(body), row[0]))
            conn.commit()
        finally:
            conn.close()

    def _delete_one_event(self, db_file):
        conn = sqlite3.connect(str(db_file))
        try:
            conn.execute("DELETE FROM events WHERE seq = (SELECT MAX(seq) FROM events)")
            conn.commit()
        finally:
            conn.close()

    def _set_db_sha(self, backup_dir):
        mpath = backup_dir / "manifest.json"
        man = json.loads(mpath.read_text())
        man["db_sha256"] = _sha_bytes((backup_dir / "lequtis.db").read_bytes())
        mpath.write_text(json.dumps(man))

    # ---- S1 ------------------------------------------------------------------
    def test_s1_refusals(self):
        self._run_goal("remember: s1 one")
        before = sorted(str(p.relative_to(self.state)) for p in self.state.rglob("*"))
        rc, payload = self._cli("backup", "--to", self.state)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "dest_inside_state")
        sub = self.state / "sub"
        rc, payload = self._cli("backup", "--to", sub)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "dest_inside_state")
        self.assertFalse(sub.exists())
        after = sorted(str(p.relative_to(self.state)) for p in self.state.rglob("*"))
        self.assertEqual(after, before)
        ne = self.root / "s1_nonempty"
        ne.mkdir()
        keep = ne / "keep.txt"
        keep.write_text("untouched")
        rc, payload = self._cli("backup", "--to", ne)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "dest_not_empty")
        self.assertEqual(keep.read_text(), "untouched")
        self.assertEqual(sorted(p.name for p in ne.iterdir()), ["keep.txt"])
        backup = self.root / "s1_backup"
        rc, payload = self._cli("backup", "--to", backup)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True)
        ne2 = self.root / "s1_nonempty_restore"
        ne2.mkdir()
        keep2 = ne2 / "keep.txt"
        keep2.write_text("untouched")
        rc, payload = self._cli("restore", "--from", backup, "--to", ne2)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "dest_not_empty")
        self.assertEqual(keep2.read_text(), "untouched")
        self.assertEqual(sorted(p.name for p in ne2.iterdir()), ["keep.txt"])

    # ---- S2 ------------------------------------------------------------------
    def test_s2_round_trip(self):
        self._run_goal("remember: round trip one")
        self._run_goal("log: round trip two")
        amber, r = self._run_goal("amber: wait for a human", expect="awaiting_approval")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        live_events, live_tip = v["events"], v["tip"]
        with lequtis.connect() as db:
            live_agenda = db.execute("SELECT COUNT(*) FROM agenda").fetchone()[0]
        backup = self.root / "s2_backup"
        rc, payload = self._cli("backup", "--to", backup)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        for name in ("lequtis.db", "anchor.json", "manifest.json"):
            self.assertTrue((backup / name).is_file(), name)
        v2 = lequtis.verify_chain()
        self.assertTrue(v2["ok"], v2)
        self.assertEqual((v2["events"], v2["tip"]), (live_events, live_tip))
        shutil.rmtree(self.state)
        self.assertFalse(self.state.exists())
        newdir = self.root / "s2_restored"
        rc, payload = self._cli("restore", "--from", backup, "--to", newdir)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        self.assertFalse(self.state.exists())
        os.environ["LEQUTIS_STATE"] = str(newdir)
        v3 = lequtis.verify_chain()
        self.assertTrue(v3["ok"], v3)
        self.assertEqual(v3["events"], live_events)
        self.assertEqual(v3["tip"], live_tip)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM agenda").fetchone()[0], live_agenda)
            st = db.execute("SELECT status FROM agenda WHERE id=?", (amber["id"],)).fetchone()["status"]
        self.assertEqual(st, "awaiting_approval")
        self._run_goal("note todo: after restore")
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_s2_signed_variant(self):
        keydir = self.root / "s2s_keydir"
        keydir.mkdir()
        key = keydir / "anchor.key"
        key.write_text("s8a-test-anchor-key-not-a-secret")
        signed = self.root / "s2s_state"
        os.environ["LEQUTIS_STATE"] = str(signed)
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(key)
        lequtis.init()
        self._run_goal("remember: signed one")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertTrue(v["anchor_authenticated"], v)
        backup = self.root / "s2s_backup"
        rc, payload = self._cli("backup", "--to", backup, state=signed)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        anchor = json.loads((backup / "anchor.json").read_text())
        self.assertIn("mac", anchor)
        self.assertEqual(len(anchor["mac"]), 64)
        newdir = self.root / "s2s_restored_key"
        rc, payload = self._cli("restore", "--from", backup, "--to", newdir)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        os.environ["LEQUTIS_STATE"] = str(newdir)
        v2 = lequtis.verify_chain()
        self.assertTrue(v2["ok"], v2)
        self.assertTrue(v2["anchor_authenticated"], v2)
        newdir2 = self.root / "s2s_restored_nokey"
        rc, payload = self._cli("restore", "--from", backup, "--to", newdir2, key=False)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        if rc == 0:
            self.assertIs(payload.get("ok"), True, payload)
            os.environ["LEQUTIS_STATE"] = str(newdir2)
            v3 = lequtis.verify_chain()
            self.assertFalse(v3["ok"], v3)
            self.assertEqual(v3.get("reason"), "anchor_unauthenticated")
        else:
            self.assertEqual(rc, 1, payload)
            self.assertIs(payload.get("ok"), False)
            self.assertEqual(payload.get("reason"), "anchor_unauthenticated")
            if (newdir2 / "lequtis.db").exists():
                os.environ["LEQUTIS_STATE"] = str(newdir2)
                v3 = lequtis.verify_chain()
                self.assertFalse(v3["ok"], v3)
                self.assertEqual(v3.get("reason"), "anchor_unauthenticated")

    # ---- S3 ------------------------------------------------------------------
    def test_s3_tampered_backup(self):
        good = self._good_backup_with_events("s3_good")
        a = self.root / "s3_a"
        shutil.copytree(good, a)
        self._edit_event_payload(a / "lequtis.db")
        rc, payload = self._cli("restore", "--from", a, "--to", self.root / "s3_a_restore")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIn(payload.get("reason"),
                      {"manifest_mismatch", "hash_mismatch", "anchor_mismatch", "anchor_not_a_prefix"})
        b = self.root / "s3_b"
        shutil.copytree(good, b)
        self._edit_event_payload(b / "lequtis.db")
        self._set_db_sha(b)
        rc, payload = self._cli("restore", "--from", b, "--to", self.root / "s3_b_restore")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIn(payload.get("reason"),
                      {"hash_mismatch", "anchor_mismatch", "anchor_not_a_prefix", "anchor_mac_mismatch"})
        c = self.root / "s3_c"
        shutil.copytree(good, c)
        self._delete_one_event(c / "lequtis.db")
        self._set_db_sha(c)
        rc, payload = self._cli("restore", "--from", c, "--to", self.root / "s3_c_restore")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIn(payload.get("reason"), {"hash_mismatch", "anchor_mismatch", "anchor_not_a_prefix"})

    # ---- S4 ------------------------------------------------------------------
    def test_s4_manifest(self):
        good = self._good_backup_with_events("s4_good")
        man = json.loads((good / "manifest.json").read_text())
        for field in ("events", "tip", "anchor_sha256", "db_sha256", "created"):
            self.assertIn(field, man)
        self.assertEqual(man["db_sha256"], _sha_bytes((good / "lequtis.db").read_bytes()))
        self.assertEqual(man["anchor_sha256"], _sha_bytes((good / "anchor.json").read_bytes()))
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertEqual(man["events"], v["events"])
        self.assertEqual(man["tip"], v["tip"])
        self.assertIsInstance(man["events"], int)
        self.assertIsInstance(man["created"], str)
        self.assertTrue(man["created"].strip())
        wrong = {"db_sha256": "0" * 64, "anchor_sha256": "0" * 64,
                 "events": man["events"] + 1, "tip": "0" * 64}
        for field, value in wrong.items():
            d = self.root / ("s4_" + field)
            shutil.copytree(good, d)
            m = json.loads((d / "manifest.json").read_text())
            m[field] = value
            (d / "manifest.json").write_text(json.dumps(m))
            rc, payload = self._cli("restore", "--from", d, "--to", self.root / ("s4_" + field + "_restore"))
            self.assertEqual(rc, 1, (field, payload))
            self.assertIs(payload.get("ok"), False, field)
            self.assertEqual(payload.get("reason"), "manifest_mismatch", field)
        d = self.root / "s4_nomanifest"
        shutil.copytree(good, d)
        (d / "manifest.json").unlink()
        rc, payload = self._cli("restore", "--from", d, "--to", self.root / "s4_nomanifest_restore")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "manifest_mismatch")

    # ---- S5 ------------------------------------------------------------------
    def test_s5_full_suite_green_and_tree_clean(self):
        if os.environ.get("LEQUTIS_S8A_CHILD") or os.environ.get("LEQUTIS_G10_CHILD") or os.environ.get("LEQUTIS_M11_CHILD"):
            self.skipTest("child run of the full suite")
        self.assertTrue((ROOT / "tests").is_dir() and any((ROOT / "tests").glob("test_*.py")))
        self.assertTrue((ROOT / "docs").is_dir() and any((ROOT / "docs").glob("*.md")))
        allowed = {ROOT / "DESIGN.md", ROOT / "tests" / "test_system4_followup_frozen.py",
                   ROOT / "tests" / "test_system5_frozen.py", ROOT / "tests" / "test_system6_frozen.py",
                   Path(__file__).resolve()}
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
                            "LEQUTIS_G10_CHILD", "LEQUTIS_M11_CHILD")}
        env["LEQUTIS_S8A_CHILD"] = "1"
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=1200)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-4000:])


if __name__ == "__main__":
    unittest.main()
