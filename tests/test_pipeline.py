import unittest

from app.pipeline import _validate_ghost


def ready_payload():
    return {
        "status": "ready",
        "threads": {
            "x": ["x" * 80],
            "bsky": ["a" * 240, "b" * 220 + " https://farrukh.top"],
            "linkedin": "LinkedIn body",
            "facebook": "Facebook body",
            "instagram": "Instagram body #TechnicalSEO #AISearch #GEO",
        },
    }


class GhostValidationTests(unittest.TestCase):
    def test_valid_payload(self):
        valid, reason = _validate_ghost(ready_payload())
        self.assertTrue(valid, reason)

    def test_string_thread_is_rejected(self):
        payload = ready_payload()
        payload["threads"]["x"] = "not a list"
        self.assertFalse(_validate_ghost(payload)[0])

    def test_early_bsky_cta_is_rejected(self):
        payload = ready_payload()
        payload["threads"]["bsky"][0] += " https://farrukh.top"
        self.assertFalse(_validate_ghost(payload)[0])


if __name__ == "__main__":
    unittest.main()
