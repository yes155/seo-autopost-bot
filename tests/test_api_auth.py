import unittest
from unittest.mock import patch

import api.index as api_index
from app.ghostwriter import RateLimitedError


class ApiAuthTests(unittest.TestCase):
    def setUp(self):
        self.original_token = api_index.ADMIN_TOKEN
        api_index.ADMIN_TOKEN = "secret"
        api_index.app.config.update(TESTING=True)
        self.client = api_index.app.test_client()

    def tearDown(self):
        api_index.ADMIN_TOKEN = self.original_token

    def test_dashboard_redirects_to_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    @patch("api.index.pipeline.prepare")
    def test_unauthenticated_preview_is_blocked(self, prepare):
        response = self.client.post("/preview")
        self.assertEqual(response.status_code, 403)
        prepare.assert_not_called()

    def test_login_creates_dashboard_session(self):
        response = self.client.post("/login", data={"token": "secret"})
        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 200)

    @patch("api.index.pipeline.prepare", side_effect=RateLimitedError("limited", retry_after=60))
    def test_rate_limit_is_reported_as_429(self, _prepare):
        self.client.post("/login", data={"token": "secret"})
        response = self.client.post("/preview")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "60")


if __name__ == "__main__":
    unittest.main()
