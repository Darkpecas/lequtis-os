import importlib.util
import json
from pathlib import Path
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("forms_intake", str(ROOT / "runtime/forms_intake/forms_intake.py"))
fi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fi)


def sub(i="tally-abc", **kw):
    o = {"submission_id": i, "source": "tally", "form": "Site brief",
         "fields": {"Room": "Living room ceiling"}, "status": "awaiting_approval"}
    o.update(kw)
    return o


class FormsIntakeTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        (self.d / "repo" / "forms").mkdir(parents=True)
        (self.d / "inbox").mkdir()

    def tearDown(self):
        self.t.cleanup()

    def put(self, obj, name=None):
        (self.d / "repo" / "forms" / (name or obj["submission_id"] + ".json")).write_text(json.dumps(obj))

    def test_sync_is_idempotent(self):
        self.put(sub())
        self.assertEqual(fi.sync(self.d / "repo", self.d / "inbox")["new"], 1)
        self.assertEqual(fi.sync(self.d / "repo", self.d / "inbox")["new"], 0)

    def test_conflict_and_bad_shapes(self):
        self.put(sub())
        fi.sync(self.d / "repo", self.d / "inbox")
        self.put(sub(form="Changed"))
        with self.assertRaises(RuntimeError):
            fi.sync(self.d / "repo", self.d / "inbox")
        self.put(sub("bad", status="approved"))
        self.put({"nope": 1}, "junk.json")
        (self.d / "inbox").joinpath("tally-abc.json").unlink()
        self.assertEqual(fi.sync(self.d / "repo", self.d / "inbox")["skipped"], 2)

    def test_symlink_and_missing_inbox(self):
        with self.assertRaises(RuntimeError):
            fi.sync(self.d / "repo", self.d / "nope")
        target = self.d / "x.json"
        target.write_text(json.dumps(sub("link")))
        os.symlink(target, self.d / "repo" / "forms" / "link.json")
        self.assertEqual(fi.sync(self.d / "repo", self.d / "inbox")["skipped"], 1)

    def test_promote_creates_then_replays(self):
        self.put(sub())
        fi.sync(self.d / "repo", self.d / "inbox")
        a = fi.promote(self.d / "inbox", "tally-abc", state=self.d / "state")
        self.assertEqual((a["returncode"], a["stdout"].splitlines()[-1]), (0, "AGENDA ITEM CREATED"))
        b = fi.promote(self.d / "inbox", "tally-abc", state=self.d / "state")
        self.assertEqual(b["stdout"].splitlines()[-1], "AGENDA ITEM EXISTS")
        with self.assertRaises(ValueError):
            fi.promote(self.d / "inbox", "../etc/passwd")


if __name__ == "__main__":
    unittest.main()
