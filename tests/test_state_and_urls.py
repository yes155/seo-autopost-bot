import json
import tempfile
import unittest
from pathlib import Path

from app.state import State
from app.urls import canonical_url


class StateAndUrlTests(unittest.TestCase):
    def test_tracking_parameters_do_not_create_new_source(self):
        first = "https://Example.com/post/?utm_source=x&b=2&a=1#part"
        second = "https://example.com/post?a=1&b=2"
        self.assertEqual(canonical_url(first), canonical_url(second))

    def test_atomic_edit_keeps_valid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            state = State(str(path))
            with state.edit() as fresh:
                fresh.mark_seen("https://example.com/post?utm_source=x")
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(loaded["seen"]), 1)
            self.assertTrue(State(str(path)).is_seen("https://example.com/post"))


if __name__ == "__main__":
    unittest.main()
