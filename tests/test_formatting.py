import unittest
from decimal import Decimal

from flask import session

from app import create_app
from app.formatting import format_inr
from app.routes.banking import (
    consume_submission_token,
    create_submission_token,
    parse_amount,
    parse_filter_amount,
    parse_filter_date,
    previous_month,
)
from app.routes.auth import generate_account_number


class IndianRupeeFormattingTests(unittest.TestCase):
    def test_formats_indian_grouping(self):
        examples = {
            "1000": "₹1,000.00",
            "10000": "₹10,000.00",
            "100000": "₹1,00,000.00",
            "1000000": "₹10,00,000.00",
        }
        for value, expected in examples.items():
            with self.subTest(value=value):
                self.assertEqual(format_inr(Decimal(value)), expected)

    def test_formats_negative_amount_and_currency_code(self):
        self.assertEqual(format_inr(Decimal("-1234567.8")), "−₹12,34,567.80")
        self.assertEqual(format_inr(Decimal("1000"), include_code=True), "₹1,000.00 INR")

    def test_rejects_non_finite_amounts(self):
        with self.assertRaises(ValueError):
            format_inr(Decimal("NaN"))


class BankingInputTests(unittest.TestCase):
    def test_parse_amount_accepts_only_positive_two_decimal_values(self):
        self.assertEqual(parse_amount("1000.50"), Decimal("1000.50"))
        for value in ("0", "-1", "1.234", "1e3", "10000000000000"):
            with self.subTest(value=value):
                self.assertIsNone(parse_amount(value))

    def test_parse_filter_date_rejects_invalid_dates(self):
        self.assertIsNone(parse_filter_date(""))
        self.assertEqual(str(parse_filter_date("2026-02-28")), "2026-02-28")
        for value in ("2026-02-30", "28-02-2026"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_filter_date(value)

    def test_parse_filter_amount_accepts_supported_nonnegative_values(self):
        self.assertIsNone(parse_filter_amount(""))
        self.assertEqual(parse_filter_amount("0"), Decimal("0.00"))
        self.assertEqual(parse_filter_amount("10"), Decimal("10.00"))
        self.assertEqual(parse_filter_amount("10.25"), Decimal("10.25"))
        self.assertEqual(
            parse_filter_amount("9999999999999.99"),
            Decimal("9999999999999.99"),
        )

    def test_parse_filter_amount_rejects_invalid_or_out_of_range_values(self):
        for value in ("-1", "1.234", "1e3", "10000000000000", "1,000", "NaN"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_filter_amount(value)

    def test_previous_month_crosses_year_boundary(self):
        self.assertEqual(str(previous_month(parse_filter_date("2026-01-01"), -1)), "2025-12-01")

    def test_submission_token_is_random_and_can_be_consumed(self):
        app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test-key-not-for-production",
            }
        )
        with app.test_request_context("/transactions/new"):
            first = create_submission_token()
            second = create_submission_token()
            self.assertEqual(len(first), 32)
            self.assertNotEqual(first, second)
            self.assertIn(first, session["transaction_tokens"])
            consume_submission_token(first)
            self.assertNotIn(first, session["transaction_tokens"])

    def test_account_numbers_are_twelve_digits(self):
        account_numbers = {generate_account_number() for _ in range(100)}
        self.assertEqual(len(account_numbers), 100)
        self.assertTrue(all(len(number) == 12 and number.isdigit() for number in account_numbers))
        self.assertTrue(all(number[0] != "0" for number in account_numbers))


if __name__ == "__main__":
    unittest.main()
