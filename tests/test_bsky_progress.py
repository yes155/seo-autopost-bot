import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.posters import bsky_poster


class BskyProgressTests(unittest.TestCase):
    def test_local_progress_survives_and_clears(self):
        redis = Mock(enabled=False)
        value = {"thread_hash": "abc", "next_index": 1}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "progress.json"
            with patch.object(bsky_poster, "LOCAL_PROGRESS", path):
                bsky_poster._save_progress(redis, "thread", value)
                self.assertEqual(bsky_poster._load_progress(redis, "thread"), value)
                bsky_poster._clear_progress(redis, "thread")
                self.assertEqual(bsky_poster._load_progress(redis, "thread"), {})


if __name__ == "__main__":
    unittest.main()
