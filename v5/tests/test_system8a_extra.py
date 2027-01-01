"""System 8a extra tests (non-frozen), from Q's ruling on Oracle's five coverage gaps
(group message 13ee5825, 28 Dec 2026 ~19:29 UTC): refused restore leaves nothing behind;
wrong-key restore is a refusal; spliced backup refused; missing or broken inputs give clean
JSON; backup leaves the live anchor unchanged. Plus the downgrade attempt Oracle probed
(signed anchor with mac stripped and identity row set to off, manifest rehashed).
Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED."""
import hashlib
import json
import os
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


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class System8aExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        lequtis.init()

    def tearDown(self):
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ["LEQUTIS_STATE"] = str(self.state)

    def _cli(self, *args, state=None, key=None):
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE", "LEQUTIS_M11_CHILD", "LEQUTIS_G10_CHILD", "LEQUTIS_S8A_CHILD", "LEQUTIS_S7_CHILD")}
        env["LEQUTIS_STATE"] = str(state if state is not None else self.state)
        if key is not None:
            env["LEQUTIS_ANCHOR_KEY_FILE"] = str(key)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py")] + [str(a) for a in args],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        try:
            payload = json.loads(p.stdout)
        except ValueError:
            self.fail("stdout is not one JSON object: %r (stderr %r)" % (p.stdout[:300], p.stderr[:300]))
        self.assertIsInstance(payload, dict)
        return p.returncode, payload

    def _run_goal(self, title):
        g = lequtis.add_goal(title)
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded", r)
        return g

    def _dir_bytes(self, d):
        return {p.name: p.read_bytes() for p in sorted(Path(d).iterdir())}

    def _backup(self, name="backup"):
        b = self.root / name
        rc, payload = self._cli("backup", "--to", b)
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload.get("ok"), True, payload)
        return b

    def _rehash_manifest(self, d):
        mp = Path(d) / "manifest.json"
        m = json.loads(mp.read_text())
        m["db_sha256"] = _sha((Path(d) / "lequtis.db").read_bytes())
        m["anchor_sha256"] = _sha((Path(d) / "anchor.json").read_bytes())
        mp.write_text(json.dumps(m))

    # ---- (1) refused restore leaves nothing behind ---------------------------
    def test_refused_restore_leaves_nothing_and_source_unchanged(self):
        self._run_goal("remember: extra one")
        good = self._backup("good")
        # manifest_mismatch: events edited
        d1 = self.root / "mm"
        shutil.copytree(good, d1)
        m = json.loads((d1 / "manifest.json").read_text())
        m["events"] = m["events"] + 1
        (d1 / "manifest.json").write_text(json.dumps(m))
        # hash_mismatch: event payload edited, manifest db hash recomputed
        d2 = self.root / "hm"
        shutil.copytree(good, d2)
        conn = sqlite3.connect(str(d2 / "lequtis.db"))
        try:
            row = conn.execute("SELECT seq, payload FROM events ORDER BY seq LIMIT 1").fetchone()
            body = json.loads(row[1])
            body["tampered"] = True
            conn.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(body), row[0]))
            conn.commit()
        finally:
            conn.close()
        self._rehash_manifest(d2)
        for d, reason in ((d1, "manifest_mismatch"), (d2, "hash_mismatch")):
            before = self._dir_bytes(d)
            dest = self.root / ("restore_" + d.name)
            rc, payload = self._cli("restore", "--from", d, "--to", dest)
            self.assertEqual(rc, 1, payload)
            self.assertIs(payload.get("ok"), False)
            self.assertEqual(payload.get("reason"), reason)
            self.assertFalse(dest.exists(), "refused restore created %s" % dest)
            self.assertEqual(self._dir_bytes(d), before)
            # an existing empty destination stays empty
            empty = self.root / ("empty_" + d.name)
            empty.mkdir()
            rc, payload = self._cli("restore", "--from", d, "--to", empty)
            self.assertEqual(rc, 1, payload)
            self.assertEqual(list(empty.iterdir()), [])
            self.assertEqual(self._dir_bytes(d), before)

    # ---- (2) signed backup restored with a different key ---------------------
    def test_wrong_key_restore_is_a_refusal(self):
        keydir = self.root / "keys"
        keydir.mkdir()
        good_key = keydir / "good.key"
        good_key.write_text("s8a-extra-good-key")
        bad_key = keydir / "bad.key"
        bad_key.write_text("s8a-extra-bad-key")
        signed = self.root / "signed_state"
        os.environ["LEQUTIS_STATE"] = str(signed)
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(good_key)
        lequtis.init()
        self._run_goal("remember: signed extra")
        b = self.root / "signed_backup"
        rc, payload = self._cli("backup", "--to", b, state=signed, key=good_key)
        self.assertEqual(rc, 0, payload)
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        dest = self.root / "wrong_key_restore"
        rc, payload = self._cli("restore", "--from", b, "--to", dest, key=bad_key)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "anchor_mac_mismatch")
        self.assertFalse(dest.exists())
        # no key at all: refused anchor_unauthenticated and nothing written
        dest2 = self.root / "no_key_restore"
        rc, payload = self._cli("restore", "--from", b, "--to", dest2)
        self.assertEqual(rc, 1, payload)
        self.assertEqual(payload.get("reason"), "anchor_unauthenticated")
        self.assertFalse(dest2.exists())
        # backing up a signed state without the key present is refused too (fail closed)
        b2 = self.root / "signed_backup_nokey"
        rc, payload = self._cli("backup", "--to", b2, state=signed)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "anchor_unauthenticated")
        self.assertFalse(b2.exists())

    # ---- (3) spliced backup --------------------------------------------------
    def test_spliced_db_and_anchor_from_two_backups_is_refused(self):
        self._run_goal("remember: splice A one")
        a = self._backup("backup_a")
        self._run_goal("log: splice B second")
        self._run_goal("log: splice B third")
        b = self._backup("backup_b")
        self.assertNotEqual(_sha((a / "lequtis.db").read_bytes()), _sha((b / "lequtis.db").read_bytes()))
        spliced = self.root / "spliced"
        spliced.mkdir()
        shutil.copyfile(a / "lequtis.db", spliced / "lequtis.db")
        shutil.copyfile(b / "anchor.json", spliced / "anchor.json")
        shutil.copyfile(a / "manifest.json", spliced / "manifest.json")
        self._rehash_manifest(spliced)
        dest = self.root / "spliced_restore"
        rc, payload = self._cli("restore", "--from", spliced, "--to", dest)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIn(payload.get("reason"), {"anchor_not_a_prefix", "anchor_mismatch"})
        self.assertFalse(dest.exists())
        # the reverse splice too
        spliced2 = self.root / "spliced2"
        spliced2.mkdir()
        shutil.copyfile(b / "lequtis.db", spliced2 / "lequtis.db")
        shutil.copyfile(a / "anchor.json", spliced2 / "anchor.json")
        shutil.copyfile(b / "manifest.json", spliced2 / "manifest.json")
        self._rehash_manifest(spliced2)
        dest2 = self.root / "spliced2_restore"
        rc, payload = self._cli("restore", "--from", spliced2, "--to", dest2)
        self.assertEqual(rc, 1, payload)
        # the longer chain against the shorter backup's anchor is anchor_behind: still a refusal,
        # a backup must never accept events beyond the anchor it was verified against
        self.assertIn(payload.get("reason"), {"anchor_not_a_prefix", "anchor_mismatch", "anchor_behind"})
        self.assertFalse(dest2.exists())

    # ---- (4) missing or broken inputs ----------------------------------------
    def test_missing_or_broken_inputs_give_clean_refusals(self):
        # restore from a non-existent directory
        rc, payload = self._cli("restore", "--from", self.root / "nope", "--to", self.root / "r1")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIsInstance(payload.get("reason"), str)
        self.assertFalse((self.root / "r1").exists())
        # a directory with no database
        empty = self.root / "empty_src"
        empty.mkdir()
        rc, payload = self._cli("restore", "--from", empty, "--to", self.root / "r2")
        self.assertEqual(rc, 1, payload)
        self.assertEqual(payload.get("reason"), "manifest_mismatch")
        self.assertFalse((self.root / "r2").exists())
        # a manifest with no database beside it
        self._run_goal("remember: broken one")
        good = self._backup("good")
        nodb = self.root / "nodb"
        nodb.mkdir()
        shutil.copyfile(good / "manifest.json", nodb / "manifest.json")
        shutil.copyfile(good / "anchor.json", nodb / "anchor.json")
        rc, payload = self._cli("restore", "--from", nodb, "--to", self.root / "r3")
        self.assertEqual(rc, 1, payload)
        self.assertEqual(payload.get("reason"), "manifest_mismatch")
        # a truncated database with the manifest rehashed to match
        trunc = self.root / "trunc"
        shutil.copytree(good, trunc)
        data = (trunc / "lequtis.db").read_bytes()
        (trunc / "lequtis.db").write_bytes(data[: len(data) // 2])
        self._rehash_manifest(trunc)
        rc, payload = self._cli("restore", "--from", trunc, "--to", self.root / "r4")
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertIn(payload.get("reason"), {"manifest_mismatch", "db_unreadable", "hash_mismatch"})
        self.assertFalse((self.root / "r4").exists())
        # garbage manifest
        garb = self.root / "garbage"
        shutil.copytree(good, garb)
        (garb / "manifest.json").write_text("{not json")
        rc, payload = self._cli("restore", "--from", garb, "--to", self.root / "r5")
        self.assertEqual(rc, 1, payload)
        self.assertEqual(payload.get("reason"), "manifest_mismatch")
        # backup with LEQUTIS_STATE naming a state that does not exist: clean refusal, no dir made
        missing_state = self.root / "never_created"
        b = self.root / "b_missing"
        rc, payload = self._cli("backup", "--to", b, state=missing_state)
        self.assertEqual(rc, 1, payload)
        self.assertIs(payload.get("ok"), False)
        self.assertEqual(payload.get("reason"), "no_database")
        self.assertFalse(missing_state.exists())
        self.assertFalse(b.exists())

    # ---- (5) backup leaves the live anchor unchanged -------------------------
    def test_backup_leaves_live_anchor_and_state_unchanged(self):
        self._run_goal("remember: anchor one")
        anchor_before = (self.state / "anchor.json").read_bytes()
        listing_before = sorted(p.name for p in self.state.iterdir())
        v_before = lequtis.verify_chain()
        b = self._backup("anchor_backup")
        self.assertEqual((self.state / "anchor.json").read_bytes(), anchor_before)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), listing_before)
        v_after = lequtis.verify_chain()
        self.assertEqual((v_after["events"], v_after["tip"]), (v_before["events"], v_before["tip"]))
        self.assertEqual((b / "anchor.json").read_bytes(), anchor_before)
        # the backup copy is a single self-contained file: no -wal or -shm beside it
        self.assertEqual(sorted(p.name for p in b.iterdir()), ["anchor.json", "lequtis.db", "manifest.json"])
        conn = sqlite3.connect(str(b / "lequtis.db"))
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "delete")
        finally:
            conn.close()

    # ---- downgrade attempt (Oracle probe) ------------------------------------
    def test_signed_backup_downgrade_attempt_is_refused(self):
        keydir = self.root / "keys"
        keydir.mkdir()
        key = keydir / "k.key"
        key.write_text("s8a-extra-downgrade-key")
        signed = self.root / "signed_state"
        os.environ["LEQUTIS_STATE"] = str(signed)
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(key)
        lequtis.init()
        self._run_goal("remember: downgrade one")
        b = self.root / "signed_backup"
        rc, payload = self._cli("backup", "--to", b, state=signed, key=key)
        self.assertEqual(rc, 0, payload)
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        forged = self.root / "forged"
        shutil.copytree(b, forged)
        conn = sqlite3.connect(str(forged / "lequtis.db"))
        try:
            conn.execute("UPDATE identity SET value='off' WHERE key='anchor_signing'")
            conn.commit()
        finally:
            conn.close()
        anchor = json.loads((forged / "anchor.json").read_text())
        anchor.pop("mac", None)
        (forged / "anchor.json").write_text(json.dumps(anchor, sort_keys=True) + "\n")
        self._rehash_manifest(forged)
        for label, kw in (("with_key", {"key": key}), ("without_key", {})):
            dest = self.root / ("downgrade_" + label)
            rc, payload = self._cli("restore", "--from", forged, "--to", dest, **kw)
            self.assertEqual(rc, 1, (label, payload))
            self.assertIs(payload.get("ok"), False, label)
            self.assertEqual(payload.get("reason"), "anchor_unauthenticated", label)
            self.assertFalse(dest.exists(), label)


if __name__ == "__main__":
    unittest.main()
