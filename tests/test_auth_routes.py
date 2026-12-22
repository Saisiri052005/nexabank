import unittest
from unittest.mock import patch

import mysql.connector
from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from app.routes.auth import REGISTRATION_NOTICE


class FakeConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.cursor_instance = FakeCursor()

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeCursor:
    def __init__(self, password_hash=None):
        self.password_hash = password_hash
        self.customer_values = None
        self.account_values = None
        self.result = None
        self.lastrowid = 73

    def execute(self, query, params=()):
        if "INSERT INTO customers" in query:
            self.customer_values = params
            self.lastrowid = 73
        elif "INSERT INTO accounts" in query:
            self.account_values = params
        elif "SELECT id, password_hash FROM customers" in query:
            self.result = {"id": 73, "password_hash": self.password_hash}
        else:
            raise AssertionError(f"Unexpected auth query: {query}")

    def fetchone(self):
        return self.result

    def close(self):
        pass


class DuplicateEmailCursor(FakeCursor):
    def execute(self, query, params=()):
        if "INSERT INTO customers" in query:
            raise mysql.connector.IntegrityError("Duplicate email", errno=1062)
        super().execute(query, params)


class AuthenticationRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test-key-not-for-production",
            }
        )
        self.client = self.app.test_client()

    def test_registration_hashes_password_and_generates_account_number(self):
        connection = FakeConnection()
        with patch("app.routes.auth.get_db", return_value=connection):
            response = self.client.post(
                "/register",
                data={
                    "full_name": "Asha Rao",
                    "email": "asha@example.test",
                    "phone": "",
                    "password": "a-strong-test-password",
                    "password_confirmation": "a-strong-test-password",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(connection.commits, 1)
        stored_password = connection.cursor_instance.customer_values[3]
        self.assertNotEqual(stored_password, "a-strong-test-password")
        self.assertTrue(check_password_hash(stored_password, "a-strong-test-password"))
        account_number = connection.cursor_instance.account_values[1]
        self.assertEqual(len(account_number), 12)
        self.assertTrue(account_number.isdigit())
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("customer_id", browser_session)
            self.assertEqual(browser_session["_flashes"][0][1], REGISTRATION_NOTICE)

    def test_duplicate_email_uses_the_same_generic_registration_response(self):
        connection = FakeConnection()
        connection.cursor_instance = DuplicateEmailCursor()
        with patch("app.routes.auth.get_db", return_value=connection):
            response = self.client.post(
                "/register",
                data={
                    "full_name": "Asha Rao",
                    "email": "asha@example.test",
                    "phone": "",
                    "password": "a-different-test-password",
                    "password_confirmation": "a-different-test-password",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("customer_id", browser_session)
            self.assertEqual(browser_session["_flashes"][0][1], REGISTRATION_NOTICE)

    def test_login_verifies_password_hash_and_sets_customer_session(self):
        password_hash = generate_password_hash("a-strong-test-password")
        cursor = FakeCursor(password_hash=password_hash)
        with (
            patch("app.routes.auth.get_db", return_value=object()),
            patch("app.routes.auth.dictionary_cursor", return_value=cursor),
        ):
            response = self.client.post(
                "/login",
                data={"email": "asha@example.test", "password": "a-strong-test-password"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/dashboard")
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["customer_id"], 73)

    def test_logout_clears_customer_session(self):
        with self.client.session_transaction() as browser_session:
            browser_session["customer_id"] = 73
        response = self.client.post("/logout")
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("customer_id", browser_session)


if __name__ == "__main__":
    unittest.main()
