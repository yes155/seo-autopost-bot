import unittest
from unittest.mock import patch

from app import research


class _State:
    def is_seen(self, _url):
        return False


class ResearchTests(unittest.TestCase):
    def test_google_news_query_has_q_parameter(self):
        captured = []

        def fake_fetch_many(urls):
            captured.extend(urls)
            return [{"entries": []} for _ in urls]

        config = {
            "research": {
                "google_news": {"enabled": True},
                "feeds": [],
                "x_feeds": [],
                "lookback_days": 7,
            }
        }
        topics = [{"name": "seo", "keywords": ["technical seo"]}]
        with patch("app.research._fetch_many", side_effect=fake_fetch_many):
            research.fetch_all(config, _State(), topics)
        self.assertEqual(len(captured), 1)
        self.assertIn("/rss/search?q=", captured[0])


if __name__ == "__main__":
    unittest.main()
