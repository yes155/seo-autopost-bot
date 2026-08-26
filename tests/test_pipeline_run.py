import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import pipeline
from app.models import Post, SourceItem
from app.state import State


class PipelineRunTests(unittest.TestCase):
    def test_dry_run_does_not_consume_source(self):
        with tempfile.TemporaryDirectory() as directory:
            state_path = str(Path(directory) / "state.json")
            config = {
                "outputs": {"state_file": state_path},
                "platforms": [
                    {"name": "bsky", "enabled": True, "mode": "auto", "monthly_cap": 10, "daily_cap": 10}
                ],
            }
            item = SourceItem(title="Title", url="https://example.com/source", source="Source")
            post = Post(text={"bsky": "body"}, source_item=item, bsky_thread=["body"])
            planned = [{"post": post, "item": item, "reservation_owner": "owner"}]
            poster = Mock()
            poster.can_post.return_value = True
            poster.post.return_value = True
            ledger = Mock()
            with (
                patch("app.pipeline.load_config", return_value=config),
                patch("app.pipeline.build_posters", return_value={"bsky": poster}),
                patch("app.pipeline.prepare", return_value=planned),
                patch("app.pipeline.SourceLedger", return_value=ledger),
            ):
                summary, results, _ = pipeline.run("config.yaml", dry_run=True, only=["bsky"])
            self.assertEqual(summary["posted"], 0)
            self.assertFalse(State(state_path).is_seen(item.url))
            ledger.release.assert_called_once_with(item.url, "owner")


if __name__ == "__main__":
    unittest.main()
