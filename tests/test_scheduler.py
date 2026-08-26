import unittest
from datetime import datetime
from unittest.mock import patch

import bsky_scheduler


class SchedulerTests(unittest.TestCase):
    @patch("bsky_scheduler.store", return_value={"posted": []})
    def test_only_latest_missed_slot_runs(self, _store):
        now = datetime(2026, 8, 26, 18, 1)
        self.assertEqual(
            bsky_scheduler.due_slots(now),
            [("2026-08-26 18:00", "18:00")],
        )


if __name__ == "__main__":
    unittest.main()
