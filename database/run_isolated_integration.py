from decimal import Decimal
import getpass
from html.parser import HTMLParser
import secrets
import sys
from pathlib import Path

import mysql.connector
from werkzeug.security import check_password_hash


DATABASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DATABASE_DIR.parent
TEST_DATABASE = "nexabank_test"
TEST_APP_USER = "nexabank_test_runner"
TEST_APP_HOST = "127.0.0.1"
TEST_DB_HOST = "127.0.0.1"
TEST_DB_PORT = 3306

sys.path.insert(0, str(DATABASE_DIR))
sys.path.insert(0, str(PROJECT_ROOT))

from setup_local import get_schema_statements


class SetupConflict(Exception):
    pass


class DashboardBalanceParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collecting = False
        self.balance_text = []
        self.balance_label = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "div" and "balance-amount" in attributes.get("class", "").split():
            self.collecting = True
            self.balance_label = attributes.get("aria-label")

    def handle_endtag(self, tag):
        if tag == "div" and self.collecting:
            self.collecting = False

    def handle_data(self, data):
        if self.collecting:
            self.balance_text.append(data)


class TransactionTitlesParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title_depth = 0
        self.titles = []
        self.current_title = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "span" and "transaction-title" in attributes.get("class", "").split():
            self.title_depth += 1
            self.current_title = []

    def handle_endtag(self, tag):
        if tag == "span" and self.title_depth:
            self.title_depth -= 1
            if not self.title_depth:
                self.titles.append("".join(self.current_title).strip())

    def handle_data(self, data):
        if self.title_depth:
            self.current_title.append(data)


def transaction_titles(response):
    parser = TransactionTitlesParser()
    parser.feed(response.get_data(as_text=True))
    return parser.titles


def verify_test_schema_is_new(admin_connection):
    cursor = admin_connection.cursor()
    try:
        cursor.execute(
            "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = %s",
            (TEST_DATABASE,),
        )
        database_exists = cursor.fetchone() is not None
        cursor.execute(
            "SELECT 1 FROM mysql.user WHERE User = %s AND Host = %s LIMIT 1",
            (TEST_APP_USER, TEST_APP_HOST),
        )
        user_exists = cursor.fetchone() is not None
    finally:
        cursor.close()

    if database_exists or user_exists:
        raise SetupConflict(
            "The isolated test database or test user already exists. "
            "No existing database or user was changed."
        )


def create_test_schema(admin_connection):
    statement = get_schema_statements()[0].replace("nexabank", TEST_DATABASE)
    cursor = admin_connection.cursor()
    try:
        cursor.execute(statement)
    finally:
        cursor.close()


def create_test_user(admin_connection, password):
    cursor = admin_connection.cursor()
    try:
        cursor.execute(
            f"CREATE USER '{TEST_APP_USER}'@'{TEST_APP_HOST}' IDENTIFIED BY %s",
            (password,),
        )
    finally:
        cursor.close()


def grant_test_user(admin_connection):
    cursor = admin_connection.cursor()
    try:
        cursor.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON `{TEST_DATABASE}`.* "
            f"TO '{TEST_APP_USER}'@'{TEST_APP_HOST}'"
        )
    finally:
        cursor.close()


def create_test_tables(admin_connection):
    cursor = admin_connection.cursor()
    try:
        for statement in get_schema_statements()[1:]:
            cursor.execute(statement.replace("nexabank", TEST_DATABASE))
    finally:
        cursor.close()


def get_form_token(client):
    with client.session_transaction() as browser_session:
        tokens = browser_session.get("transaction_tokens", [])
        if not tokens:
            raise AssertionError("The transaction form did not create a submission token.")
        return tokens[-1]


def read_customer_and_account(app, email):
    from app.db import get_db

    with app.app_context():
        connection = get_db()
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT c.id, c.full_name, c.email, c.phone, c.password_hash,
                       a.id AS account_id,
                       a.account_number, a.balance
                FROM customers c
                JOIN accounts a ON a.customer_id = c.id
                WHERE c.email = %s
                """,
                (email,),
            )
            result = cursor.fetchone()
        finally:
            cursor.close()
    if result is None:
        raise AssertionError("The registered customer and account were not persisted.")
    return result


def read_account_and_transaction_count(app, account_id):
    from app.db import get_db

    with app.app_context():
        connection = get_db()
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT a.balance, COUNT(t.id) AS transaction_count
                FROM accounts a
                LEFT JOIN transactions t ON t.account_id = a.id
                WHERE a.id = %s
                GROUP BY a.id, a.balance
                """,
                (account_id,),
            )
            result = cursor.fetchone()
        finally:
            cursor.close()
    if result is None:
        raise AssertionError("The account balance could not be read back from MySQL.")
    return result


def run_application_checks(test_password):
    from app import create_app

    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": secrets.token_urlsafe(48),
            "DB_HOST": TEST_DB_HOST,
            "DB_PORT": str(TEST_DB_PORT),
            "DB_NAME": TEST_DATABASE,
            "DB_USER": TEST_APP_USER,
            "DB_PASSWORD": test_password,
        }
    )
    client = app.test_client()
    email = f"nexabank-integration-{secrets.token_hex(8)}@example.test"
    password = secrets.token_urlsafe(24)

    response = client.post(
        "/register",
        data={
            "full_name": "NexaBank Integration Test",
            "email": email,
            "phone": "",
            "password": password,
            "password_confirmation": password,
        },
    )
    if response.status_code != 302 or response.headers["Location"] != "/login":
        raise AssertionError("Registration did not return the generic sign-in response.")
    registration_notice = client.get("/login")
    if b"Your request was received. Try signing in or review your details." not in registration_notice.data:
        raise AssertionError("A successful registration did not show the generic notice.")

    saved = read_customer_and_account(app, email)
    if not check_password_hash(saved["password_hash"], password):
        raise AssertionError("Registration did not persist a valid password hash.")
    account_number = saved["account_number"]
    if len(account_number) != 12 or not account_number.isdigit():
        raise AssertionError("Registration did not generate a 12-digit account number.")
    if saved["balance"] != 0:
        raise AssertionError("A new account did not start with a zero balance.")
    print("PASS registration, hashed password, generated account number, and initial balance")

    duplicate_client = app.test_client()
    duplicate_password = secrets.token_urlsafe(24)
    duplicate_response = duplicate_client.post(
        "/register",
        data={
            "full_name": "Different Submitted Name",
            "email": email,
            "phone": "",
            "password": duplicate_password,
            "password_confirmation": duplicate_password,
        },
    )
    if (
        duplicate_response.status_code != 302
        or duplicate_response.headers["Location"] != response.headers["Location"]
    ):
        raise AssertionError("Duplicate-email registration had a distinguishable redirect response.")
    duplicate_notice = duplicate_client.get("/login")
    if b"Your request was received. Try signing in or review your details." not in duplicate_notice.data:
        raise AssertionError("Duplicate-email registration did not show the generic notice.")
    if b"already exists" in duplicate_notice.data.lower():
        raise AssertionError("Duplicate-email registration revealed account existence.")
    print("PASS non-enumerating duplicate-email registration response")

    second_client = app.test_client()
    second_email = f"nexabank-integration-{secrets.token_hex(8)}@example.test"
    second_password = secrets.token_urlsafe(24)
    second_registration = second_client.post(
        "/register",
        data={
            "full_name": "NexaBank Second Integration Test",
            "email": second_email,
            "phone": "",
            "password": second_password,
            "password_confirmation": second_password,
        },
        follow_redirects=True,
    )
    if (
        second_registration.status_code != 200
        or b"Your request was received." not in second_registration.data
    ):
        raise AssertionError("A second isolated registration did not succeed.")
    second_saved = read_customer_and_account(app, second_email)
    if (
        second_saved["id"] == saved["id"]
        or second_saved["account_id"] == saved["account_id"]
        or second_saved["account_number"] == account_number
    ):
        raise AssertionError("Separate registrations received a duplicate account number.")
    print("PASS unique account numbers across separate registrations")

    if client.get("/dashboard").status_code != 302:
        raise AssertionError("Registration unexpectedly authenticated the customer.")
    if client.get("/dashboard").status_code != 302:
        raise AssertionError("Logout did not protect the dashboard.")
    response = client.post(
        "/login",
        data={"email": email, "password": "incorrect-password"},
    )
    if response.status_code != 200 or b"incorrect" not in response.data.lower():
        raise AssertionError("Invalid login credentials were not rejected.")
    response = client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )
    if response.status_code != 200 or b"TOTAL AVAILABLE BALANCE" not in response.data:
        raise AssertionError("Valid login did not render the dashboard.")
    if "₹0.00".encode() not in response.data or account_number.encode() not in response.data:
        raise AssertionError("The first customer dashboard did not show their own new account.")

    second_login = second_client.post(
        "/login",
        data={"email": second_email, "password": second_password},
        follow_redirects=True,
    )
    if second_login.status_code != 200 or b"TOTAL AVAILABLE BALANCE" not in second_login.data:
        raise AssertionError("The second customer could not log in.")
    if "NexaBank Second Integration Test".encode() not in second_login.data:
        raise AssertionError("The second customer dashboard showed the wrong profile.")
    if second_saved["account_number"].encode() not in second_login.data:
        raise AssertionError("The second customer dashboard showed the wrong account number.")
    if account_number.encode() in second_login.data or email.encode() in second_login.data:
        raise AssertionError("The second customer dashboard exposed the first customer's details.")
    if "₹0.00".encode() not in second_login.data:
        raise AssertionError("The second customer's balance was not independent and empty.")
    print("PASS two separate logins show each customer's own profile and account")

    response = client.post(
        "/profile",
        data={"full_name": "NexaBank Integration Updated", "phone": "5550100"},
        follow_redirects=True,
    )
    if response.status_code != 200 or b"profile has been updated" not in response.data.lower():
        raise AssertionError("The customer profile update did not succeed.")
    print("PASS customer profile update")

    response = client.get("/transactions/new?type=deposit")
    if response.status_code != 200 or b"Indian Rupee (INR)" not in response.data:
        raise AssertionError("The deposit form did not render with INR details.")
    deposit_token = get_form_token(client)
    deposit_response = client.post(
        "/transactions/new?type=deposit",
        data={
            "transaction_type": "deposit",
            "amount": "100.00",
            "description": "Integration test deposit",
            "submission_token": deposit_token,
        },
    )
    if deposit_response.status_code != 302:
        raise AssertionError("A valid deposit was not recorded.")
    receipt = client.get(deposit_response.headers["Location"])
    if receipt.status_code != 200 or b"window.print()" not in receipt.data:
        raise AssertionError("The deposit receipt or print control did not render.")
    if "₹100.00 INR".encode() not in receipt.data:
        raise AssertionError("The deposit receipt did not display INR.")
    print("PASS deposit, database commit, INR receipt, and printable receipt")

    with client.session_transaction() as browser_session:
        browser_session["transaction_tokens"] = [deposit_token]
    duplicate = client.post(
        "/transactions/new?type=deposit",
        data={
            "transaction_type": "deposit",
            "amount": "100.00",
            "description": "Integration test deposit",
            "submission_token": deposit_token,
        },
    )
    if duplicate.status_code != 302 or duplicate.headers["Location"] != deposit_response.headers["Location"]:
        raise AssertionError("A repeated deposit did not return its original receipt.")
    account_state = read_account_and_transaction_count(app, saved["account_id"])
    if account_state["balance"] != Decimal("100.00") or account_state["transaction_count"] != 1:
        raise AssertionError("A duplicate submission mutated the balance or transaction ledger.")
    print("PASS duplicate-submission protection and persisted balance")

    response = client.get("/transactions/new?type=withdrawal")
    if response.status_code != 200:
        raise AssertionError("The withdrawal form did not render.")
    withdrawal_token = get_form_token(client)
    withdrawal_response = client.post(
        "/transactions/new?type=withdrawal",
        data={
            "transaction_type": "withdrawal",
            "amount": "25.50",
            "description": "Integration test withdrawal",
            "submission_token": withdrawal_token,
        },
    )
    if withdrawal_response.status_code != 302:
        raise AssertionError("A valid withdrawal was not recorded.")
    account_state = read_account_and_transaction_count(app, saved["account_id"])
    if account_state["balance"] != Decimal("74.50") or account_state["transaction_count"] != 2:
        raise AssertionError("The withdrawal did not persist the expected balance and ledger entry.")
    print("PASS withdrawal and persisted balance update")

    response = client.get("/transactions/new?type=withdrawal")
    overdraw_token = get_form_token(client)
    overdraw = client.post(
        "/transactions/new?type=withdrawal",
        data={
            "transaction_type": "withdrawal",
            "amount": "1000.00",
            "description": "Integration test overdraft attempt",
            "submission_token": overdraw_token,
        },
    )
    if overdraw.status_code != 200 or b"Insufficient funds" not in overdraw.data:
        raise AssertionError("An overdraw attempt was not rejected.")
    account_state = read_account_and_transaction_count(app, saved["account_id"])
    if account_state["balance"] != Decimal("74.50") or account_state["transaction_count"] != 2:
        raise AssertionError("An overdraw attempt changed the balance or transaction ledger.")
    print("PASS overdraft rejection without database mutation")

    history = client.get(
        "/transactions?q=Integration%20test%20deposit&type=deposit"
        "&date_from=2000-01-01&amount_min=100.00&amount_max=100.00"
    )
    if (
        history.status_code != 200
        or transaction_titles(history) != ["Integration test deposit"]
    ):
        raise AssertionError("Transaction history search/filter did not return the deposit.")
    dashboard = client.get("/dashboard")
    balance_parser = DashboardBalanceParser()
    balance_parser.feed(dashboard.get_data(as_text=True))
    rendered_balance = "".join(balance_parser.balance_text)
    if (
        dashboard.status_code != 200
        or "₹74.50" not in rendered_balance
        or balance_parser.balance_label != "₹74.50 INR"
    ):
        raise AssertionError("The dashboard did not render the persisted INR balance.")
    if "₹100.00".encode() not in dashboard.data or "₹25.50".encode() not in dashboard.data:
        raise AssertionError("Dashboard analytics did not render deposit/withdrawal totals in INR.")
    print("PASS transaction history filters and dashboard analytics")

    first_transaction_id = int(deposit_response.headers["Location"].rstrip("/").split("/")[-2])
    cross_customer_receipt = second_client.get(
        f"/transactions/{first_transaction_id}/receipt"
    )
    if cross_customer_receipt.status_code != 404:
        raise AssertionError("The second customer accessed the first customer's receipt URL.")
    second_history_before = second_client.get("/transactions")
    second_account_before_transactions = read_account_and_transaction_count(
        app, second_saved["account_id"]
    )
    if (
        second_history_before.status_code != 200
        or b"No activity to show" not in second_history_before.data
        or second_account_before_transactions["transaction_count"] != 0
        or transaction_titles(second_history_before)
        or saved["account_number"].encode() in second_history_before.data
    ):
        with second_client.session_transaction() as second_session:
            authenticated_id = second_session.get("customer_id")
        raise AssertionError(
            "The second customer's history isolation failed "
            f"(session customer={authenticated_id}, expected customer={second_saved['id']}, "
            f"account={second_saved['account_id']}; own transaction count="
            f"{second_account_before_transactions['transaction_count']}; first transaction content present="
            f"{transaction_titles(second_history_before)})."
        )
    filtered_second_history = second_client.get(
        "/transactions?q=Integration%20test%20deposit&type=deposit"
        "&date_from=2000-01-01&amount_min=100.00&amount_max=100.00"
    )
    if (
        filtered_second_history.status_code != 200
        or b"No matching transactions" not in filtered_second_history.data
        or transaction_titles(filtered_second_history)
    ):
        raise AssertionError("Search, date, and amount filters exposed another customer's transaction.")
    print("PASS cross-customer receipt URLs and history are denied")

    second_profile_response = second_client.post(
        "/profile",
        data={
            "full_name": "NexaBank Second Integration Updated",
            "phone": "5550200",
            "customer_id": str(saved["id"]),
        },
        follow_redirects=True,
    )
    if (
        second_profile_response.status_code != 200
        or b"profile has been updated" not in second_profile_response.data.lower()
    ):
        raise AssertionError("The second customer's profile did not update.")
    second_saved = read_customer_and_account(app, second_email)
    first_saved_after_profile = read_customer_and_account(app, email)
    if second_saved["full_name"] != "NexaBank Second Integration Updated":
        raise AssertionError("The second profile update was not persisted to the signed-in customer.")
    if first_saved_after_profile["full_name"] != "NexaBank Integration Updated":
        raise AssertionError("A forged customer_id changed the first customer's profile.")
    print("PASS profile ownership ignores submitted customer identifiers")

    second_deposit_form = second_client.get("/transactions/new?type=deposit")
    if second_deposit_form.status_code != 200:
        raise AssertionError("The second customer's deposit form did not render.")
    second_deposit_token = get_form_token(second_client)
    second_deposit_response = second_client.post(
        "/transactions/new?type=deposit",
        data={
            "transaction_type": "deposit",
            "amount": "30.00",
            "description": "Second customer's deposit",
            "submission_token": second_deposit_token,
        },
    )
    if second_deposit_response.status_code != 302:
        raise AssertionError("The second customer's deposit did not succeed.")
    second_transaction_id = int(
        second_deposit_response.headers["Location"].rstrip("/").split("/")[-2]
    )
    cross_customer_receipt = client.get(
        f"/transactions/{second_transaction_id}/receipt"
    )
    if cross_customer_receipt.status_code != 404:
        raise AssertionError("The first customer accessed the second customer's receipt URL.")
    first_state_after_second_deposit = read_account_and_transaction_count(app, saved["account_id"])
    second_state = read_account_and_transaction_count(app, second_saved["account_id"])
    if (
        first_state_after_second_deposit["balance"] != Decimal("74.50")
        or first_state_after_second_deposit["transaction_count"] != 2
        or second_state["balance"] != Decimal("30.00")
        or second_state["transaction_count"] != 1
    ):
        raise AssertionError("The second customer's deposit changed the wrong account or ledger.")
    second_amount_history = second_client.get(
        "/transactions?type=deposit&amount_min=25.00&amount_max=30.00"
    )
    if (
        second_amount_history.status_code != 200
        or transaction_titles(second_amount_history) != ["Second customer's deposit"]
    ):
        raise AssertionError("The second customer's amount-range history filter returned incorrect rows.")

    second_withdrawal_form = second_client.get("/transactions/new?type=withdrawal")
    if second_withdrawal_form.status_code != 200:
        raise AssertionError("The second customer's withdrawal form did not render.")
    second_withdrawal_token = get_form_token(second_client)
    second_withdrawal_response = second_client.post(
        "/transactions/new?type=withdrawal",
        data={
            "transaction_type": "withdrawal",
            "amount": "5.00",
            "description": "Second customer's withdrawal",
            "submission_token": second_withdrawal_token,
        },
    )
    if second_withdrawal_response.status_code != 302:
        raise AssertionError("The second customer's withdrawal did not succeed.")
    first_state_after_second_withdrawal = read_account_and_transaction_count(app, saved["account_id"])
    second_state = read_account_and_transaction_count(app, second_saved["account_id"])
    if (
        first_state_after_second_withdrawal["balance"] != Decimal("74.50")
        or first_state_after_second_withdrawal["transaction_count"] != 2
        or second_state["balance"] != Decimal("25.00")
        or second_state["transaction_count"] != 2
    ):
        raise AssertionError("The second customer's withdrawal changed the wrong account or ledger.")
    first_history_after_second_tx = client.get("/transactions")
    second_history_after_second_tx = second_client.get("/transactions")
    if (
        "Second customer's deposit" in transaction_titles(first_history_after_second_tx)
        or "Second customer's withdrawal" in transaction_titles(first_history_after_second_tx)
        or "Integration test deposit" in transaction_titles(second_history_after_second_tx)
        or "Integration test withdrawal" in transaction_titles(second_history_after_second_tx)
    ):
        raise AssertionError("Transaction histories were not isolated after both customers transacted.")
    first_dashboard_after_second_tx = client.get("/dashboard")
    second_dashboard_after_second_tx = second_client.get("/dashboard")
    if (
        "₹74.50".encode() not in first_dashboard_after_second_tx.data
        or "₹100.00".encode() not in first_dashboard_after_second_tx.data
        or "₹25.50".encode() not in first_dashboard_after_second_tx.data
        or "₹25.00".encode() not in second_dashboard_after_second_tx.data
        or "₹30.00".encode() not in second_dashboard_after_second_tx.data
        or "₹5.00".encode() not in second_dashboard_after_second_tx.data
        or "₹100.00".encode() in second_dashboard_after_second_tx.data
        or "₹25.50".encode() in second_dashboard_after_second_tx.data
    ):
        raise AssertionError("Dashboard balances or analytics were not isolated per customer.")
    print("PASS independent deposits, withdrawals, balances, and transaction histories for both customers")

    signed_cookie = second_client.get_cookie(app.config["SESSION_COOKIE_NAME"])
    if signed_cookie is None:
        raise AssertionError("The authenticated customer session cookie was not set.")
    forged_client = app.test_client()
    replacement_character = "A" if signed_cookie.value[-1] != "A" else "B"
    forged_client.set_cookie(
        app.config["SESSION_COOKIE_NAME"],
        signed_cookie.value[:-1] + replacement_character,
    )
    forged_session_response = forged_client.get("/dashboard")
    if (
        forged_session_response.status_code != 302
        or forged_session_response.headers["Location"] != "/login"
    ):
        raise AssertionError("A tampered session cookie could access an authenticated customer page.")
    print("PASS tampered session cookies cannot impersonate a customer")

    client.post("/logout")
    if client.get("/transactions").status_code != 302:
        raise AssertionError("Logout did not protect transaction history.")
    print("PASS authenticated-route protection after logout")

def main():
    root_password = getpass.getpass("Enter the MySQL root password (input is hidden): ")
    try:
        admin_connection = mysql.connector.connect(
            host=TEST_DB_HOST,
            port=TEST_DB_PORT,
            user="root",
            password=root_password,
            connection_timeout=8,
            autocommit=True,
        )
    except mysql.connector.Error as error:
        code = f" MySQL error {error.errno}." if error.errno else ""
        state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
        print("Could not authenticate to MySQL at 127.0.0.1:3306 as root." + code + state)
        return 1
    root_password = None

    test_password = secrets.token_urlsafe(32)
    created_schema = False
    created_user = False
    exit_code = 1
    try:
        verify_test_schema_is_new(admin_connection)
        create_test_schema(admin_connection)
        created_schema = True
        create_test_user(admin_connection, test_password)
        created_user = True
        grant_test_user(admin_connection)
        create_test_tables(admin_connection)
        run_application_checks(test_password)
        print("All isolated MySQL integration checks passed.")
        exit_code = 0
    except SetupConflict as error:
        print(f"Setup stopped: {error}")
    except AssertionError as error:
        print(f"Integration test failed: {error}")
    except mysql.connector.Error as error:
        code = f" MySQL error {error.errno}." if error.errno else ""
        state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
        print("The isolated MySQL integration run failed." + code + state)
    finally:
        if created_user:
            cursor = admin_connection.cursor()
            try:
                cursor.execute(f"DROP USER IF EXISTS '{TEST_APP_USER}'@'{TEST_APP_HOST}'")
            except mysql.connector.Error as error:
                code = f" MySQL error {error.errno}." if error.errno else ""
                state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
                print("Temporary test-user cleanup failed." + code + state)
                exit_code = 1
            finally:
                cursor.close()
        if created_schema:
            cursor = admin_connection.cursor()
            try:
                cursor.execute(f"DROP DATABASE `{TEST_DATABASE}`")
            except mysql.connector.Error as error:
                code = f" MySQL error {error.errno}." if error.errno else ""
                state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
                print("Isolated test-database cleanup failed." + code + state)
                exit_code = 1
            finally:
                cursor.close()
        admin_connection.close()
    if created_schema:
        print("The isolated test database and synthetic records were removed.")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
