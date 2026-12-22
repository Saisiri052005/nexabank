import re
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation

import mysql.connector
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from app.auth import login_required
from app.db import dictionary_cursor, get_db, rollback_quietly

banking_bp = Blueprint("banking", __name__)
AMOUNT_PATTERN = re.compile(r"^\d{1,13}(?:\.\d{1,2})?$")
TOKEN_PATTERN = re.compile(r"^[0-9a-f]{32}$")
PAGE_SIZE = 25


def parse_amount(raw_value):
    value = raw_value.strip()
    if not AMOUNT_PATTERN.fullmatch(value):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0 or amount > Decimal("9999999999999.99"):
        return None
    return amount.quantize(Decimal("0.01"))


def create_submission_token():
    tokens = session.get("transaction_tokens", [])
    token = secrets.token_hex(16)
    session["transaction_tokens"] = (tokens + [token])[-8:]
    return token


def consume_submission_token(token):
    tokens = session.get("transaction_tokens", [])
    session["transaction_tokens"] = [stored for stored in tokens if stored != token]


def month_start(year, month):
    return date(year, month, 1)


def previous_month(value, offset):
    month_index = value.year * 12 + value.month - 1 + offset
    return date(month_index // 12, month_index % 12 + 1, 1)


def parse_filter_date(value):
    if not value:
        return None
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use a valid YYYY-MM-DD date.")
    return parsed


def parse_filter_amount(value):
    value = value.strip()
    if not value:
        return None
    if not AMOUNT_PATTERN.fullmatch(value):
        raise ValueError("Enter a valid amount with at most two decimal places.")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("Enter a valid amount with at most two decimal places.") from None
    if not amount.is_finite() or amount < 0 or amount > Decimal("9999999999999.99"):
        raise ValueError("Enter an amount within the supported range.")
    return amount.quantize(Decimal("0.01"))


@banking_bp.get("/")
def home():
    if session.get("customer_id"):
        return redirect(url_for("banking.dashboard"))
    return redirect(url_for("auth.login"))


@banking_bp.get("/dashboard")
@login_required
def dashboard(customer):
    connection = get_db()
    cursor = dictionary_cursor(connection)
    cursor.execute(
        """
        SELECT t.id, t.reference, t.transaction_type, t.amount, t.balance_after,
               t.description, t.created_at
        FROM transactions t
        WHERE t.account_id = %s
          AND EXISTS (
              SELECT 1 FROM accounts owned
              WHERE owned.id = t.account_id AND owned.customer_id = %s
          )
        ORDER BY t.created_at DESC, t.id DESC
        LIMIT 5
        """,
        (customer["account_id"], customer["id"]),
    )
    recent_transactions = cursor.fetchall()
    cursor.execute(
        """
        SELECT
            COUNT(*) AS transaction_count,
            COALESCE(SUM(CASE WHEN transaction_type = 'deposit' THEN amount ELSE 0 END), 0) AS total_deposits,
            COALESCE(SUM(CASE WHEN transaction_type = 'withdrawal' THEN amount ELSE 0 END), 0) AS total_withdrawals
        FROM transactions t
        WHERE t.account_id = %s
          AND EXISTS (
              SELECT 1 FROM accounts owned
              WHERE owned.id = t.account_id AND owned.customer_id = %s
          )
        """,
        (customer["account_id"], customer["id"]),
    )
    analytics = cursor.fetchone()
    current_month = month_start(date.today().year, date.today().month)
    first_month = previous_month(current_month, -5)
    cursor.execute(
        """
        SELECT YEAR(created_at) AS period_year, MONTH(created_at) AS period_month,
               COALESCE(SUM(CASE WHEN transaction_type = 'deposit' THEN amount ELSE 0 END), 0) AS deposits,
               COALESCE(SUM(CASE WHEN transaction_type = 'withdrawal' THEN amount ELSE 0 END), 0) AS withdrawals
        FROM transactions t
        WHERE t.account_id = %s AND t.created_at >= %s
          AND EXISTS (
              SELECT 1 FROM accounts owned
              WHERE owned.id = t.account_id AND owned.customer_id = %s
          )
        GROUP BY YEAR(t.created_at), MONTH(t.created_at)
        ORDER BY period_year, period_month
        """,
        (customer["account_id"], first_month, customer["id"]),
    )
    monthly_rows = cursor.fetchall()
    cursor.close()
    monthly_totals = {
        (row["period_year"], row["period_month"]): row
        for row in monthly_rows
    }
    chart_months = [previous_month(current_month, offset) for offset in range(-5, 1)]
    chart_data = {
        "labels": [month.strftime("%b %Y") for month in chart_months],
        "deposits": [
            str(monthly_totals.get((month.year, month.month), {}).get("deposits", Decimal("0.00")))
            for month in chart_months
        ],
        "withdrawals": [
            str(monthly_totals.get((month.year, month.month), {}).get("withdrawals", Decimal("0.00")))
            for month in chart_months
        ],
    }
    return render_template(
        "banking/dashboard.html",
        customer=customer,
        recent_transactions=recent_transactions,
        analytics=analytics,
        chart_data=chart_data,
    )


@banking_bp.route("/transactions/new", methods=("GET", "POST"))
@login_required
def new_transaction(customer):
    transaction_type = request.args.get("type", "deposit").lower()
    if transaction_type not in ("deposit", "withdrawal"):
        abort(404)

    if request.method == "POST":
        posted_type = request.form.get("transaction_type", "").lower()
        amount = parse_amount(request.form.get("amount", ""))
        description = request.form.get("description", "").strip()
        submission_token = request.form.get("submission_token", "")

        if posted_type not in ("deposit", "withdrawal"):
            abort(400)
        transaction_type = posted_type
        valid_tokens = session.get("transaction_tokens", [])
        if not TOKEN_PATTERN.fullmatch(submission_token) or submission_token not in valid_tokens:
            flash("This transaction form has expired. Review the details and try again.", "warning")
            submission_token = create_submission_token()
        elif amount is None:
            flash("Enter a positive amount with no more than two decimal places.", "danger")
        elif len(description) > 160:
            flash("Description must be 160 characters or fewer.", "danger")
        else:
            connection = get_db()
            cursor = dictionary_cursor(connection)
            try:
                connection.start_transaction()
                cursor.execute(
                    "SELECT balance FROM accounts WHERE id = %s AND customer_id = %s FOR UPDATE",
                    (customer["account_id"], customer["id"]),
                )
                account = cursor.fetchone()
                if account is None:
                    connection.rollback()
                    abort(404)

                cursor.execute(
                    "SELECT id FROM transactions WHERE account_id = %s AND reference = %s FOR UPDATE",
                    (customer["account_id"], submission_token),
                )
                existing_transaction = cursor.fetchone()
                if existing_transaction is not None:
                    connection.rollback()
                    consume_submission_token(submission_token)
                    return redirect(
                        url_for(
                            "banking.receipt",
                            transaction_id=existing_transaction["id"],
                        )
                    )

                balance = Decimal(account["balance"])
                if transaction_type == "withdrawal" and amount > balance:
                    connection.rollback()
                    flash("Insufficient funds. Your balance has not changed.", "danger")
                else:
                    new_balance = balance + amount if transaction_type == "deposit" else balance - amount
                    cursor.execute(
                        "UPDATE accounts SET balance = %s WHERE id = %s AND customer_id = %s",
                        (new_balance, customer["account_id"], customer["id"]),
                    )
                    cursor.execute(
                        """
                        INSERT INTO transactions
                            (account_id, reference, transaction_type, amount, balance_after, description)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            customer["account_id"],
                            submission_token,
                            transaction_type,
                            amount,
                            new_balance,
                            description or f"{transaction_type.title()}",
                        ),
                    )
                    transaction_id = cursor.lastrowid
                    connection.commit()
                    consume_submission_token(submission_token)
                    flash(f"{transaction_type.title()} recorded successfully.", "success")
                    return redirect(url_for("banking.receipt", transaction_id=transaction_id))
            except mysql.connector.Error as error:
                rollback_quietly(connection)
                current_app.logger.error(
                    "Transaction could not be completed (errno=%s, sqlstate=%s)",
                    error.errno,
                    error.sqlstate,
                )
                flash("The transaction could not be completed. No changes were saved.", "danger")
            finally:
                cursor.close()

        if request.method == "POST":
            return render_template(
                "banking/transaction_form.html",
                customer=customer,
                transaction_type=transaction_type,
                submission_token=submission_token,
            )

    submission_token = create_submission_token()
    return render_template(
        "banking/transaction_form.html",
        customer=customer,
        transaction_type=transaction_type,
        submission_token=submission_token,
    )


@banking_bp.get("/transactions")
@login_required
def transaction_history(customer):
    search = request.args.get("q", "").strip()
    if len(search) > 100:
        abort(400, description="Search text must be 100 characters or fewer.")

    transaction_type = request.args.get("type", "all").lower()
    if transaction_type not in ("all", "deposit", "withdrawal"):
        abort(400, description="Select a valid transaction type.")

    raw_date_from = request.args.get("date_from", "").strip()
    raw_date_to = request.args.get("date_to", "").strip()
    raw_amount_min = request.args.get("amount_min", "").strip()
    raw_amount_max = request.args.get("amount_max", "").strip()
    try:
        date_from = parse_filter_date(raw_date_from)
        date_to = parse_filter_date(raw_date_to)
        amount_min = parse_filter_amount(raw_amount_min)
        amount_max = parse_filter_amount(raw_amount_max)
    except ValueError:
        flash("Enter valid date and amount filters.", "danger")
        return redirect(
            url_for(
                "banking.transaction_history",
                q=search or None,
                type=transaction_type,
                date_from=raw_date_from or None,
                date_to=raw_date_to or None,
                amount_min=raw_amount_min or None,
                amount_max=raw_amount_max or None,
            )
        )
    if date_from and date_to and date_from > date_to:
        flash("The start date must be on or before the end date.", "danger")
        return redirect(
            url_for(
                "banking.transaction_history",
                q=search or None,
                type=transaction_type,
                date_from=raw_date_from or None,
                date_to=raw_date_to or None,
                amount_min=raw_amount_min or None,
                amount_max=raw_amount_max or None,
            )
        )
    if amount_min is not None and amount_max is not None and amount_min > amount_max:
        flash("The minimum amount must be less than or equal to the maximum amount.", "danger")
        return redirect(
            url_for(
                "banking.transaction_history",
                q=search or None,
                type=transaction_type,
                date_from=raw_date_from or None,
                date_to=raw_date_to or None,
                amount_min=raw_amount_min or None,
                amount_max=raw_amount_max or None,
            )
        )

    filters = {
        "q": search,
        "type": transaction_type,
        "date_from": raw_date_from,
        "date_to": raw_date_to,
        "amount_min": raw_amount_min,
        "amount_max": raw_amount_max,
    }
    conditions = [
        "t.account_id = %s",
        "EXISTS (SELECT 1 FROM accounts owned "
        "WHERE owned.id = t.account_id AND owned.customer_id = %s)",
    ]
    values = [customer["account_id"], customer["id"]]
    if transaction_type != "all":
        conditions.append("t.transaction_type = %s")
        values.append(transaction_type)
    if search:
        conditions.append("(t.description LIKE %s OR t.reference LIKE %s)")
        search_pattern = f"%{search}%"
        values.extend((search_pattern, search_pattern))
    if date_from:
        conditions.append("t.created_at >= %s")
        values.append(date_from)
    if date_to:
        conditions.append("t.created_at < DATE_ADD(%s, INTERVAL 1 DAY)")
        values.append(date_to)
    if amount_min is not None:
        conditions.append("t.amount >= %s")
        values.append(amount_min)
    if amount_max is not None:
        conditions.append("t.amount <= %s")
        values.append(amount_max)
    where_clause = " AND ".join(conditions)

    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    connection = get_db()
    cursor = dictionary_cursor(connection)
    cursor.execute(
        f"SELECT COUNT(*) AS total FROM transactions t WHERE {where_clause}",
        tuple(values),
    )
    total = cursor.fetchone()["total"]
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, total_pages)
    cursor.execute(
        f"""
        SELECT t.id, t.reference, t.transaction_type, t.amount, t.balance_after,
               t.description, t.created_at
        FROM transactions t
        WHERE {where_clause}
        ORDER BY t.created_at DESC, t.id DESC
        LIMIT %s OFFSET %s
        """,
        (*values, PAGE_SIZE, (page - 1) * PAGE_SIZE),
    )
    transactions = cursor.fetchall()
    cursor.close()
    return render_template(
        "banking/history.html",
        customer=customer,
        transactions=transactions,
        filters=filters,
        page=page,
        page_size=PAGE_SIZE,
        total=total,
        total_pages=total_pages,
    )


@banking_bp.get("/transactions/<int:transaction_id>/receipt")
@login_required
def receipt(customer, transaction_id):
    connection = get_db()
    cursor = dictionary_cursor(connection)
    cursor.execute(
        """
        SELECT t.id, t.reference, t.transaction_type, t.amount, t.balance_after,
               t.description, t.created_at
        FROM transactions t
        WHERE t.id = %s AND t.account_id = %s
          AND EXISTS (
              SELECT 1 FROM accounts owned
              WHERE owned.id = t.account_id AND owned.customer_id = %s
          )
        """,
        (transaction_id, customer["account_id"], customer["id"]),
    )
    transaction = cursor.fetchone()
    cursor.close()
    if transaction is None:
        abort(404)
    return render_template(
        "banking/receipt.html",
        customer=customer,
        transaction=transaction,
    )


@banking_bp.route("/profile", methods=("GET", "POST"))
@login_required
def profile(customer):
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip() or None
        if not full_name or len(full_name) > 120:
            flash("Enter your name (up to 120 characters).", "danger")
        elif phone and len(phone) > 32:
            flash("Phone number must be 32 characters or fewer.", "danger")
        else:
            connection = get_db()
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "UPDATE customers SET full_name = %s, phone = %s WHERE id = %s",
                    (full_name, phone, customer["id"]),
                )
                connection.commit()
                flash("Your profile has been updated.", "success")
                return redirect(url_for("banking.profile"))
            except mysql.connector.Error:
                rollback_quietly(connection)
                current_app.logger.exception("Profile update failed")
                flash("Your profile could not be updated.", "danger")
            finally:
                cursor.close()

    return render_template("banking/profile.html", customer=customer)
