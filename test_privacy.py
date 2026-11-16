import os
import unittest
from unittest.mock import patch
from app import app


class PrivacyTests(unittest.TestCase):
    def test_public_pages_and_security_headers(self):
        with app.test_client() as client:
            for path in ("/gizlilik", "/kvkk", "/veri-silme", "/kullanim-kosullari"):
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("mobile.css", response.text)
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertIn('href="/veri-silme"', response.text)

    def test_missing_details_are_visible_and_config_values_are_escaped(self):
        with patch.dict(os.environ, {"LEGAL_OPERATOR": "<script>unsafe</script>", "LEGAL_EMAIL": ""}):
            with app.test_client() as client:
                text = client.get("/gizlilik").text
                self.assertIn("Taslak:", text)
                self.assertNotIn("<script>unsafe</script>", text)
                self.assertIn("&lt;script&gt;unsafe&lt;/script&gt;", text)

    def test_complete_details_remove_draft_notice(self):
        details = {key: "Verified operator value" for key in
                   ("LEGAL_OPERATOR", "LEGAL_EMAIL", "LEGAL_ADDRESS", "LEGAL_RETENTION", "LEGAL_PROCESSORS", "LEGAL_TRANSFERS")}
        with patch.dict(os.environ, details):
            with app.test_client() as client:
                self.assertNotIn("Taslak:", client.get("/kvkk").text)


if __name__ == "__main__":
    unittest.main()
