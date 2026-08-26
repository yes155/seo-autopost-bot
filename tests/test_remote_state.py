import unittest
from unittest.mock import Mock

from app.remote_state import SourceLedger


class SourceLedgerTests(unittest.TestCase):
    def test_reservation_uses_atomic_set_nx(self):
        redis = Mock(enabled=True)
        redis.command.return_value = "OK"
        ledger = SourceLedger(redis)
        self.assertTrue(ledger.reserve("https://example.com/post", "owner", ttl=60))
        command = redis.command.call_args.args
        self.assertEqual(command[0], "SET")
        self.assertEqual(command[-3:], ("NX", "EX", 60))

    def test_existing_reservation_is_not_acquired(self):
        redis = Mock(enabled=True)
        redis.command.return_value = None
        ledger = SourceLedger(redis)
        self.assertFalse(ledger.reserve("https://example.com/post", "owner"))

    def test_finalize_checks_reservation_owner(self):
        redis = Mock(enabled=True)
        redis.command.return_value = 1
        ledger = SourceLedger(redis)
        ledger.finalize("https://example.com/post", "posted", owner="owner")
        command = redis.command.call_args.args
        self.assertEqual(command[0], "EVAL")
        self.assertIn("owner", command)


if __name__ == "__main__":
    unittest.main()
