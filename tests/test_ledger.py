import sqlite3
import unittest

from fillguard.coverage.service import temp_db
from fillguard.errors import IntegrityError
from fillguard.ledger.contracts import GENESIS_HASH
from fillguard.ledger.service import Ledger


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.path = temp_db()
        self.ledger = Ledger(self.path)

    def tearDown(self):
        self.ledger.close()

    def test_chain_starts_at_genesis_and_links(self):
        e0 = self.ledger.append("a", {"x": 1})
        e1 = self.ledger.append("b", {"x": 2})
        self.assertEqual(e0.prev_hash, GENESIS_HASH)
        self.assertEqual(e1.prev_hash, e0.entry_hash)
        report = self.ledger.verify_chain()
        self.assertTrue(report["ok"])
        self.assertEqual(report["entries"], 2)

    def test_persistence_and_restart_verification(self):
        self.ledger.append("a", {"x": 1})
        tail = self.ledger.verify_chain()["tail_hash"]
        self.ledger.close()

        reopened = Ledger(self.path)  # constructor verifies chain
        self.assertEqual(reopened.verify_chain()["tail_hash"], tail)
        self.assertEqual(len(reopened.entries()), 1)
        reopened.close()

    def test_payload_tampering_breaks_chain(self):
        self.ledger.append("a", {"x": 1})
        self.ledger.close()
        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE entries SET payload=? WHERE seq=0", ('{"x":999}',))
        conn.commit()
        conn.close()
        with self.assertRaises(IntegrityError):
            Ledger(self.path)

    def test_link_tampering_breaks_chain(self):
        self.ledger.append("a", {"x": 1})
        self.ledger.append("b", {"x": 2})
        self.ledger.close()
        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE entries SET prev_hash=? WHERE seq=1", ("f" * 64,))
        conn.commit()
        conn.close()
        with self.assertRaises(IntegrityError):
            Ledger(self.path)

    def test_transaction_rollback_keeps_chain_consistent(self):
        before = len(self.ledger.entries())
        with self.assertRaises(RuntimeError):
            with self.ledger.transaction() as cur:
                self.ledger._append(cur, "half-done", {})
                raise RuntimeError("boom")
        self.assertEqual(len(self.ledger.entries()), before)
        self.assertTrue(self.ledger.verify_chain()["ok"])

    def test_kv_state(self):
        with self.ledger.transaction() as cur:
            self.ledger.set_kv(cur, "k", {"v": [1, 2]})
        self.assertEqual(self.ledger.get_kv("k"), {"v": [1, 2]})
        self.assertIsNone(self.ledger.get_kv("missing"))
