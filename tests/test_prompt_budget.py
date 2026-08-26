import json
import os
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import requests  # noqa: F401
except ModuleNotFoundError:
    requests_stub = types.ModuleType("requests")
    requests_stub.RequestException = Exception
    requests_stub.HTTPError = Exception
    requests_stub.get = None
    requests_stub.post = None
    sys.modules["requests"] = requests_stub

from app import ghostwriter


def _item():
    return SimpleNamespace(
        title="A useful SEO source",
        summary="A grounded source summary",
        source="Example",
        published=None,
        url="https://example.com/article",
        article_excerpt="",
    )


def _completion():
    response = Mock(status_code=200)
    response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "status": "ready",
                            "topic_tag": "geo",
                            "source_citation": "Example",
                            "threads": {"bsky": ["a" * 250, "b" * 250]},
                        }
                    )
                }
            }
        ]
    }
    return response


class PromptBudgetTests(unittest.TestCase):
    def test_all_platform_prompt_stays_compact(self):
        prompt = (
            Path(__file__).resolve().parents[1] / "config" / "ghostwriter.md"
        ).read_text(encoding="utf-8")
        self.assertLessEqual(len(prompt), 5000)

    def test_article_excerpt_is_capped(self):
        item = _item()
        del item.article_excerpt
        response = Mock(
            text="<p>" + ("useful evidence " * 1000) + "</p>",
            headers={"Content-Type": "text/html"},
        )
        response.raise_for_status.return_value = None
        with patch("app.ghostwriter.requests.get", return_value=response):
            excerpt = ghostwriter._article_excerpt(item)
        self.assertLessEqual(len(excerpt), ghostwriter.ARTICLE_EXCERPT_CHARS)

    def test_practitioner_note_is_capped(self):
        message = ghostwriter.build_user_message(
            "{{practitioner_note}}\n{{source_material}}",
            _item(),
            practitioner_note="n" * 5000,
        )
        self.assertNotIn("n" * (ghostwriter.PRACTITIONER_NOTE_CHARS + 1), message)

    def test_title_only_feed_entry_is_not_substantive(self):
        item = _item()
        item.title = "Local SEO assessment launches"
        item.summary = "Local SEO assessment launches &nbsp;&nbsp; Example News"
        self.assertFalse(ghostwriter.has_substantive_source(item))

    def test_article_excerpt_is_substantive(self):
        item = _item()
        item.article_excerpt = "Evidence-backed reporting. " * 20
        self.assertTrue(ghostwriter.has_substantive_source(item))

    def test_invalid_bsky_can_be_repaired_from_x_thread(self):
        x_thread = [
            "Specific primary categories consistently outperform generic categories in local results because they align the business entity more closely with the searcher's requested service.",
            "Profile completeness supports that category signal: accurate hours, services, descriptions and attributes reduce ambiguity about what the business offers and where it operates.",
            "Additional categories should extend the primary service rather than turn the profile into a list of loosely related offerings. Relevance is more useful than category volume.",
            "Audit the primary category against the actual query, then compare relevant additional categories with visible competitors before changing the profile.",
            "Want help with SEO, GEO or local search? → https://farrukh.top",
        ]
        repaired = ghostwriter.repair_bsky_thread(x_thread)
        self.assertIn(len(repaired), (2, 3))
        self.assertTrue(all(250 <= len(post) <= 290 for post in repaired))
        self.assertTrue(all("farrukh.top" not in post for post in repaired[:-1]))
        self.assertIn("farrukh.top", repaired[-1])

    def test_unsupported_quantitative_claims_are_removed(self):
        parsed = {
            "threads": {
                "x": [
                    "The source found a 36% improvement.",
                    "An invented secondary claim promises another 5-10% lift.",
                    "This qualitative explanation has no unsupported measurement.",
                ],
                "linkedin": (
                    "The analysis covered 1.8 M profiles. "
                    "A separate 46% claim does not appear in the source."
                ),
            }
        }
        grounded, removed = ghostwriter.ground_quantitative_claims(
            parsed,
            "The study covered 1.8 million profiles and reported a ~36% improvement.",
        )
        self.assertEqual(removed, 2)
        self.assertEqual(len(grounded["threads"]["x"]), 2)
        self.assertNotIn("5-10%", " ".join(grounded["threads"]["x"]))
        self.assertIn("1.8 M", grounded["threads"]["linkedin"])
        self.assertNotIn("46%", grounded["threads"]["linkedin"])

    def test_request_timeout_is_long_enough_for_compound(self):
        with patch.dict(os.environ, {"OPENAI_TIMEOUT_SECONDS": "75"}, clear=False):
            self.assertEqual(ghostwriter._request_timeout(), 75)
        with patch.dict(os.environ, {"OPENAI_TIMEOUT_SECONDS": "invalid"}, clear=False):
            self.assertEqual(
                ghostwriter._request_timeout(), ghostwriter.DEFAULT_REQUEST_TIMEOUT
            )

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test"}, clear=False)
    @patch("app.ghostwriter.requests.post")
    def test_all_platform_completion_budget(self, post):
        post.return_value = _completion()
        ghostwriter.generate(_item(), "system", "{{source_material}}")
        self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 1600)

    @patch.dict(
        os.environ,
        {
            "OPENAI_API_KEY": "test",
            "OPENAI_MODEL": "groq/compound",
            "OPENAI_BASE_URL": "https://api.groq.com/openai/v1",
        },
        clear=True,
    )
    @patch("app.ghostwriter.requests.post")
    def test_compound_413_retries_once_with_direct_model(self, post):
        too_large = Mock(status_code=413, text="")
        too_large.json.return_value = {
            "error": {"message": "Request body is too large"}
        }
        post.side_effect = [too_large, _completion()]

        result = ghostwriter.generate(_item(), "system", "{{source_material}}")

        self.assertEqual(result["status"], "ready")
        self.assertEqual(post.call_count, 2)
        first_payload = post.call_args_list[0].kwargs["json"]
        fallback_payload = post.call_args_list[1].kwargs["json"]
        self.assertEqual(first_payload["model"], "groq/compound")
        self.assertEqual(fallback_payload["model"], "openai/gpt-oss-120b")
        self.assertEqual(fallback_payload["reasoning_effort"], "low")
        self.assertEqual(fallback_payload["response_format"], {"type": "json_object"})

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
        post.return_value = _completion()
        hooks = [f"HOOK_{index:02d}_" + ("x" * 1000) for index in range(30)]

        ghostwriter.generate(
            _item(),
            "system",
            "{{source_material}}",
            platforms=["bsky"],
            recent_hooks=hooks,
        )

        payload = post.call_args.kwargs["json"]
        user = payload["messages"][1]["content"]
        self.assertEqual(payload["max_tokens"], 700)
        self.assertNotIn("HOOK_24_", user)
        self.assertIn("HOOK_25_", user)
        self.assertIn("HOOK_29_", user)
        self.assertNotIn("x" * (ghostwriter.RECENT_HOOK_CHARS + 1), user)


if __name__ == "__main__":
    unittest.main()
