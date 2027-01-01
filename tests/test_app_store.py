import contextlib
import hashlib
import sqlite3
import unittest

from tests.app_helpers import KernelFixture, ROOT  # noqa: F401 (adds ROOT to sys.path)

from app import store


def writedb(path):
    return contextlib.closing(sqlite3.connect(path))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.k = KernelFixture()
        self.addCleanup(self.k.cleanup)
        self.gates = ROOT / "knowledge" / "LIVE_LOOP_GATES.json"

    def test_missing_db_yields_none(self):
        with store.snapshot(self.k.dir / "nope.db") as conn:
            self.assertIsNone(conn)

    def test_empty_uninitialised_db_is_not_an_error(self):
        sqlite3.connect(self.k.db).close()
        with store.snapshot(self.k.db) as conn:
            self.assertEqual(store.today(conn, self.gates)["agenda"], [])
            self.assertFalse(store.status(conn)["initialised"])
            self.assertEqual(store.memory_search(conn, "x"), [])
            self.assertEqual(store.evidence(conn)["events"], [])

    def test_none_conn_is_handled_everywhere(self):
        self.assertEqual(store.today(None, self.gates)["agenda"], [])
        self.assertFalse(store.status(None)["initialised"])
        self.assertEqual(store.memory_search(None, "x"), [])
        self.assertEqual(store.evidence(None)["events"], [])

    def test_agenda_ordered_by_priority_desc(self):
        self.k.init()
        with writedb(self.k.db) as db:
            for i, (t, p) in enumerate([("low", 1), ("high", 9), ("mid", 5)]):
                db.execute(
                    "INSERT INTO agenda(id,title,status,priority,created,updated)"
                    " VALUES(?,?,?,?,?,?)", (f"a{i}", t, "open", p, "t", "t"))
            db.commit()
        with store.snapshot(self.k.db) as conn:
            titles = [r["title"] for r in store.today(conn, self.gates)["agenda"]]
        self.assertEqual(titles, ["high", "mid", "low"])

    def test_next_action_is_highest_priority_open_goal(self):
        self.k.init()
        with writedb(self.k.db) as db:
            db.execute("INSERT INTO agenda(id,title,status,priority,created,updated)"
                       " VALUES('a1','top','open',9,'t','t')")
            db.commit()
        with store.snapshot(self.k.db) as conn:
            self.assertEqual(store.today(conn, self.gates)["next_action"]["title"], "top")

    def test_memory_search_treats_percent_literally(self):
        self.k.init()
        self.k.cli("remember", "margin is 100% of cost")
        self.k.cli("remember", "one thing")
        with store.snapshot(self.k.db) as conn:
            self.assertEqual(len(store.memory_search(conn, "100%")), 1)
            self.assertEqual(store.memory_search(conn, "1%"), [])
            self.assertEqual(store.memory_search(conn, "o_e"), [])

    def test_snapshot_sees_uncheckpointed_wal_rows(self):
        self.k.init()
        keeper = sqlite3.connect(self.k.db)  # keeps WAL from checkpointing on close
        keeper.execute("PRAGMA journal_mode=WAL")
        keeper.execute("INSERT INTO memory(id,kind,content,created,updated)"
                       " VALUES('m-wal','semantic','wal-only-row','t','t')")
        keeper.commit()
        try:
            with store.snapshot(self.k.db) as conn:
                found = store.memory_search(conn, "wal-only-row")
            self.assertEqual(len(found), 1)
        finally:
            keeper.close()

    def test_chain_ok_on_fresh_db_and_detects_tamper(self):
        self.k.init()
        self.k.cli("heartbeat")
        with store.snapshot(self.k.db) as conn:
            ev = store.evidence(conn)
        self.assertTrue(ev["chain"]["ok"])
        self.assertGreater(ev["chain"]["count"], 0)
        with writedb(self.k.db) as db:
            db.execute("UPDATE events SET payload='{\"x\":1}' WHERE seq=("
                       "SELECT MAX(seq) FROM events)")
            db.commit()
        with store.snapshot(self.k.db) as conn:
            ev = store.evidence(conn)
        self.assertFalse(ev["chain"]["ok"])
        self.assertIn("broken_at", ev["chain"])

    def test_snapshot_never_modifies_original(self):
        self.k.init()
        before = sha(self.k.db)
        with store.snapshot(self.k.db) as conn:
            store.today(conn, self.gates)
            store.status(conn)
            store.evidence(conn)
        self.assertEqual(sha(self.k.db), before)

    def test_long_memory_truncated_in_search(self):
        self.k.init()
        self.k.cli("remember", "z" * 5000)
        with store.snapshot(self.k.db) as conn:
            rows = store.memory_search(conn, "zzz")
        self.assertLessEqual(len(rows[0]["content"]), 2000)

    def test_status_counts(self):
        self.k.init()
        self.k.cli("heartbeat")
        with store.snapshot(self.k.db) as conn:
            st = store.status(conn)
        self.assertTrue(st["initialised"])
        self.assertIn("memory", st)
        self.assertIsNotNone(st["last_heartbeat"])


if __name__ == "__main__":
    unittest.main()
