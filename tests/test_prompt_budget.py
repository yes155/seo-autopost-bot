import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import ghostwriter


class PromptBudgetTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {
            "OPENAI_API_KEY": "test",
            "OPENAI_MODEL": "groq/compound",
            "OPENAI_BASE_URL": "https://api.groq.com/openai/v1",
        },
    )
    @patch("app.ghostwriter.requests.post")
    def test_recent_hook_history_is_bounded(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "status": "ready",
                                "threads": {"bsky": ["a" * 250, "b" * 250]},
                            }
                        )
                    }
                }
            ]
        }
        post.return_value = response
        item = SimpleNamespace(
            title="Test",
            summary="Summary",
            source="Source",
            published=None,
            url="https://example.com/article",
            article_excerpt="",
        )
        hooks = [f"HOOK_{index:02d}_" + ("x" * 1000) for index in range(30)]

        ghostwriter.generate(
            item,
            "system",
            "{{source_material}}",
            platforms=["bsky"],
            recent_hooks=hooks,
        )

        user = post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertNotIn("HOOK_19_", user)
        self.assertIn("HOOK_20_", user)
        self.assertIn("HOOK_29_", user)
        self.assertNotIn("x" * 401, user)


if __name__ == "__main__":
    unittest.main()
