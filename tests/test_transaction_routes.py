import unittest
from decimal import Decimal
from unittest.mock import patch

from app import create_app


class FakeConnection:
    def __init__(self):
        self.started = 0
        self.commits = 0
        self.rollbacks = 0

    def start_transaction(self):
        self.started += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeCursor:
    def __init__(self, *, balance=Decimal("100.00"), existing_transaction=None):
        self.balance = balance
        self.existing_transaction = existing_transaction
        self.result = None
        self.lastrowid = 41
        self.executed = []
        self.account_updates = []
        self.inserted_transactions = []

    def execute(self, query, params=()):
        self.executed.append((query, params))
        if "FROM customers c" in query:
            self.result = {
                "id": 7,
                "full_name": "Test Customer",
                "email": "customer@example.test",
                "phone": None,
                "created_at": None,
                "account_id": 11,
                "account_number": "123456789012",
                "balance": self.balance,
                "account_created_at": None,
            }
        elif "SELECT balance FROM accounts" in query:
            self.result = {"balance": self.balance}
        elif "SELECT id FROM transactions WHERE account_id" in query:
            self.result = self.existing_transaction
        elif "UPDATE accounts SET balance" in query:
            self.account_updates.append(params)
            self.result = None
        elif "INSERT INTO transactions" in query:
            self.inserted_transactions.append(params)
            self.result = None
        else:
            raise AssertionError(f"Unexpected test query: {query}")

    def fetchone(self):
        return self.result

    def close(self):
        pass


class TransactionRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test-key-not-for-production",
            }
        )
        self.client = self.app.test_client()

    def post_transaction(self, transaction_type, amount, token, connection, cursor):
        auth_cursor = FakeCursor(balance=cursor.balance)
        with self.client.session_transaction() as browser_session:
            browser_session["customer_id"] = 7
            browser_session["transaction_tokens"] = [token]

        with (
            patch("app.auth.get_db", return_value=connection),
            patch("app.routes.banking.get_db", return_value=connection),
            patch("app.auth.dictionary_cursor", return_value=auth_cursor),
            patch("app.routes.banking.dictionary_cursor", return_value=cursor),
        ):
            response = self.client.post(
                f"/transactions/new?type={transaction_type}",
                data={
                    "transaction_type": transaction_type,
                    "amount": amount,
                    "description": "Test-only mocked operation",
                    "submission_token": token,
                },
            )
        return response, auth_cursor

    def test_deposit_updates_balance_and_inserts_transaction_atomically(self):
        token = "a" * 32
        connection = FakeConnection()
        cursor = FakeCursor(balance=Decimal("100.00"))

        response, auth_cursor = self.post_transaction("deposit", "25.50", token, connection, cursor)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/transactions/41/receipt"))
        self.assertEqual(connection.started, 1)
        self.assertEqual(connection.commits, 2)
        self.assertEqual(connection.rollbacks, 0)
        self.assertEqual(cursor.account_updates, [(Decimal("125.50"), 11, 7)])
        self.assertEqual(cursor.inserted_transactions[0][1], token)
        self.assertEqual(len([query for query, _ in auth_cursor.executed if "FROM customers c" in query]), 1)

    def test_withdrawal_cannot_overdraw_balance(self):
        connection = FakeConnection()
        cursor = FakeCursor(balance=Decimal("50.00"))

        response, _ = self.post_transaction("withdrawal", "75.00", "b" * 32, connection, cursor)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.started, 1)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(cursor.account_updates, [])
        self.assertEqual(cursor.inserted_transactions, [])
        self.assertIn(b"Insufficient funds", response.data)

    def test_withdrawal_debits_balance_and_records_ledger_entry(self):
        token = "d" * 32
        connection = FakeConnection()
        cursor = FakeCursor(balance=Decimal("100.00"))

        response, _ = self.post_transaction("withdrawal", "25.50", token, connection, cursor)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(cursor.account_updates, [(Decimal("74.50"), 11, 7)])
        self.assertEqual(cursor.inserted_transactions[0][1], token)
        self.assertEqual(connection.commits, 2)

    def test_repeated_submission_returns_existing_receipt_without_mutation(self):
        connection = FakeConnection()
        cursor = FakeCursor(
            balance=Decimal("100.00"),
            existing_transaction={"id": 99},
        )

        response, _ = self.post_transaction("deposit", "25.00", "c" * 32, connection, cursor)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/transactions/99/receipt"))
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(cursor.account_updates, [])
        self.assertEqual(cursor.inserted_transactions, [])


if __name__ == "__main__":
    unittest.main()
