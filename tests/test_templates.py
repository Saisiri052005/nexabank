import unittest
from datetime import datetime
from decimal import Decimal

from flask import render_template

from app import create_app


class CurrencyTemplateTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test-key-not-for-production",
            }
        )
        self.customer = {
            "id": 1,
            "full_name": "Asha Rao",
            "email": "asha@example.test",
            "phone": None,
            "created_at": datetime(2026, 1, 1),
            "account_id": 1,
            "account_number": "123456789012",
            "balance": Decimal("1000000.00"),
            "account_created_at": datetime(2026, 1, 1),
        }

    def test_dashboard_formats_balance_and_analytics_in_inr(self):
        with self.app.test_request_context("/dashboard"):
            html = render_template(
                "banking/dashboard.html",
                customer=self.customer,
                recent_transactions=[],
                analytics={
                    "transaction_count": 0,
                    "total_deposits": Decimal("100000.00"),
                    "total_withdrawals": Decimal("10000.00"),
                },
                chart_data={"labels": [], "deposits": [], "withdrawals": []},
            )
        self.assertIn("10,00,000.00", html)
        self.assertIn("1,00,000.00", html)
        self.assertIn('aria-label="₹10,00,000.00 INR"', html)
        self.assertIn("₹", html)
        self.assertIn("INR", html)
        self.assertNotIn("USD", html)

    def test_receipt_formats_amount_and_balance_in_inr(self):
        transaction = {
            "id": 1,
            "reference": "a" * 32,
            "transaction_type": "deposit",
            "amount": Decimal("100000.00"),
            "balance_after": Decimal("1000000.00"),
            "description": "Test deposit",
            "created_at": datetime(2026, 1, 2, 12, 30),
        }
        with self.app.test_request_context("/transactions/1/receipt"):
            html = render_template(
                "banking/receipt.html",
                customer=self.customer,
                transaction=transaction,
            )
        self.assertIn("₹1,00,000.00 INR", html)
        self.assertIn("₹10,00,000.00 INR", html)
        self.assertNotIn("USD", html)

    def test_history_template_renders_filters_pagination_and_inr_amounts(self):
        transaction = {
            "id": 8,
            "reference": "b" * 32,
            "transaction_type": "withdrawal",
            "amount": Decimal("10000.00"),
            "balance_after": Decimal("990000.00"),
            "description": "Monthly bill",
            "created_at": datetime(2026, 2, 1, 9, 15),
        }
        with self.app.test_request_context("/transactions"):
            html = render_template(
                "banking/history.html",
                customer=self.customer,
                transactions=[transaction],
                filters={
                    "q": "bill",
                    "type": "withdrawal",
                    "date_from": "",
                    "date_to": "",
                    "amount_min": "500",
                    "amount_max": "10000",
                },
                page=1,
                page_size=25,
                total=26,
                total_pages=2,
            )
        self.assertIn("name=\"q\"", html)
        self.assertIn("name=\"date_from\"", html)
        self.assertIn('name="amount_min"', html)
        self.assertIn('value="500"', html)
        self.assertIn("amount_max=10000", html)
        self.assertIn("−₹10,000.00", html)
        self.assertIn("1 / 2", html)
        self.assertNotIn("USD", html)

    def test_transaction_form_has_inr_and_submission_token(self):
        with self.app.test_request_context("/transactions/new?type=deposit"):
            html = render_template(
                "banking/transaction_form.html",
                customer=self.customer,
                transaction_type="deposit",
                submission_token="a" * 32,
            )
        self.assertIn("Enter an amount in INR", html)
        self.assertIn("<span>₹</span>", html)
        self.assertIn("name=\"submission_token\"", html)


if __name__ == "__main__":
    unittest.main()
