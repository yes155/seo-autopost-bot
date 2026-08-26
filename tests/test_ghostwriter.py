import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import ghostwriter


class GhostwriterRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.item = SimpleNamespace(
            title="Test", summary="Summary", source="Source", published=None,
            url="https://example.com/article", article_excerpt="",
        )

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "groq/compound"})
    @patch("app.ghostwriter.requests.post")
    def test_long_rate_limit_propagates(self, post):
        response = Mock(status_code=429, headers={"Retry-After": "120"})
        response.json.return_value = {"error": {"message": "rate limited"}}
        post.return_value = response
        with self.assertRaises(ghostwriter.RateLimitedError) as raised:
            ghostwriter.generate(self.item, "system", "{{source_material}}")
        self.assertEqual(raised.exception.retry_after, 120)
        self.assertEqual(post.call_count, 1)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "groq/compound"})
    @patch("time.sleep")
    @patch("app.ghostwriter.requests.post")
    def test_short_rate_limit_retries_only_once(self, post, _sleep):
        response = Mock(status_code=429, headers={"Retry-After": "1"})
        response.json.return_value = {"error": {"message": "rate limited"}}
        post.return_value = response
        with self.assertRaises(ghostwriter.RateLimitedError):
            ghostwriter.generate(self.item, "system", "{{source_material}}")
        self.assertEqual(post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
