import unittest

from app import create_app


class PublicAndProtectedRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test-key-not-for-production",
            }
        )
        self.client = self.app.test_client()

    def test_login_and_registration_pages_render(self):
        self.assertEqual(self.client.get("/login").status_code, 200)
        self.assertEqual(self.client.get("/register").status_code, 200)

    def test_private_routes_redirect_without_a_session(self):
        for path in ("/dashboard", "/transactions", "/profile"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], "/login")


if __name__ == "__main__":
    unittest.main()
