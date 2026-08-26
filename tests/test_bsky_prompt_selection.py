import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import pipeline


# Bluesky-only jobs must not load the five-platform system prompt.
class BlueskyPromptSelectionTests(unittest.TestCase):
    def test_bsky_only_uses_compact_prompt(self):
        with tempfile.TemporaryDirectory() as directory:
            state_file = str(Path(directory) / "state.json")
            config = {
                "outputs": {
                    "state_file": state_file,
                    "ghostwriter_prompt": "config/full.md",
                    "ghostwriter_bsky_prompt": "config/bsky.md",
                    "ghostwriter_user_prompt": "config/user.md",
                    "practitioner_note": "",
                },
                "topics": [],
                "research": {
                    "feeds": [],
                    "x_feeds": [],
                    "google_news": {"enabled": False},
                    "lookback_days": 7,
                },
            }
            with (
                patch("app.pipeline.load_config", return_value=config),
                patch("app.pipeline.ghostwriter.load_prompt", return_value="prompt") as load_prompt,
                patch("app.pipeline.research.fetch_all", return_value=[]),
            ):
                result = pipeline.prepare(
                    "config/config.yaml",
                    persist=False,
                    platforms=["bsky"],
                )

        self.assertEqual(result, [])
        self.assertEqual(load_prompt.call_args_list[0].args[0], "config/bsky.md")
        self.assertEqual(load_prompt.call_args_list[1].args[0], "config/user.md")


if __name__ == "__main__":
    unittest.main()
