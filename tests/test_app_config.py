import os
import unittest
from unittest.mock import patch

from app import create_app


class SessionCookieConfigurationTests(unittest.TestCase):
    def create_with_environment(self, environment):
        with patch("app.load_dotenv"), patch.dict(os.environ, environment, clear=True):
            return create_app({"TESTING": True})

    def test_secure_cookie_defaults_on_for_production(self):
        app = self.create_with_environment({"FLASK_ENV": "production"})
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])

    def test_http_cookie_is_allowed_for_explicit_local_development(self):
        app = self.create_with_environment(
            {"FLASK_ENV": "development", "SESSION_COOKIE_SECURE": "false"}
        )
        self.assertFalse(app.config["SESSION_COOKIE_SECURE"])

    def test_http_cookie_is_rejected_outside_development(self):
        with self.assertRaisesRegex(RuntimeError, "only when FLASK_ENV=development"):
            self.create_with_environment(
                {"FLASK_ENV": "production", "SESSION_COOKIE_SECURE": "false"}
            )

    def test_invalid_secure_cookie_setting_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "must be set to true or false"):
            self.create_with_environment(
                {"FLASK_ENV": "development", "SESSION_COOKIE_SECURE": "yes"}
            )


if __name__ == "__main__":
    unittest.main()
