import getpass
import re
import secrets
import sys
from pathlib import Path

import mysql.connector


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"
ENV_FILE = PROJECT_ROOT / ".env"
DB_HOST = "127.0.0.1"
DB_PORT = 3306
DB_NAME = "nexabank"
APP_USER = "nexabank_app"
APP_HOST = "127.0.0.1"
APP_PASSWORD_PATTERN = re.compile(r"^[A-Za-z0-9!@#$%^&*()_+=-]{16,128}$")


class SetupStopped(Exception):
    pass


def prompt_password(prompt):
    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        raise SetupStopped("Setup cancelled before any database changes.")


def get_schema_statements():
    lines = SCHEMA_FILE.read_text(encoding="utf-8").splitlines()
    sql = "\n".join(line for line in lines if not line.lstrip().startswith("--"))
    statements = [statement.strip() for statement in sql.split(";")]
    return [statement for statement in statements if statement]


def check_prerequisites():
    if ENV_FILE.exists():
        raise SetupStopped(
            ".env already exists. No files or database objects were changed; review its settings first."
        )
    if not SCHEMA_FILE.is_file():
        raise SetupStopped("database/schema.sql was not found. No changes were made.")


def connect_as_root(password):
    try:
        return mysql.connector.connect(
            host=DB_HOST,
            port=DB_PORT,
            user="root",
            password=password,
            connection_timeout=8,
            autocommit=True,
        )
    except mysql.connector.Error as error:
        code = f" MySQL error {error.errno}." if error.errno else ""
        state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
        raise SetupStopped(
            "Could not authenticate to MySQL at 127.0.0.1:3306 as root."
            + code
            + state
            + " Check the service and try again; the password was not displayed."
        )


def check_existing_objects(connection):
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT VERSION()")
        version = cursor.fetchone()[0]
        cursor.execute(
            "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = %s",
            (DB_NAME,),
        )
        database_exists = cursor.fetchone() is not None
        cursor.execute(
            "SELECT 1 FROM mysql.user WHERE User = %s AND Host = %s LIMIT 1",
            (APP_USER, APP_HOST),
        )
        app_user_exists = cursor.fetchone() is not None
    finally:
        cursor.close()

    if database_exists or app_user_exists:
        details = []
        if database_exists:
            details.append(f"database '{DB_NAME}' already exists")
        if app_user_exists:
            details.append(f"MySQL user '{APP_USER}'@'{APP_HOST}' already exists")
        raise SetupStopped(
            f"MySQL {version} is reachable, but "
            + " and ".join(details)
            + ". No database or account changes were made; review existing objects before retrying."
        )

    print(f"MySQL {version} is reachable. The NexaBank database and application user do not exist.")


def prompt_app_password():
    while True:
        password = prompt_password(
            "Choose a new nexabank_app password (16-128 letters, digits, or !@#$%^&*()_+=-): "
        )
        if not APP_PASSWORD_PATTERN.fullmatch(password):
            print("Use 16-128 characters from the displayed set. The password is not echoed.")
            continue
        confirmation = prompt_password("Confirm the nexabank_app password: ")
        if password != confirmation:
            print("The passwords did not match. Try again.")
            continue
        return password


def create_database_and_tables(connection):
    cursor = connection.cursor()
    try:
        for statement in get_schema_statements():
            cursor.execute(statement)
    finally:
        cursor.close()


def create_application_user(connection, password):
    cursor = connection.cursor()
    try:
        cursor.execute(
            f"CREATE USER '{APP_USER}'@'{APP_HOST}' IDENTIFIED BY %s",
            (password,),
        )
        cursor.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON `{DB_NAME}`.* "
            f"TO '{APP_USER}'@'{APP_HOST}'"
        )
    finally:
        cursor.close()


def write_environment(password):
    secret_key = secrets.token_urlsafe(48)
    contents = "\n".join(
        (
            "FLASK_ENV=development",
            f"SECRET_KEY='{secret_key}'",
            f"DB_HOST={DB_HOST}",
            f"DB_PORT={DB_PORT}",
            f"DB_NAME={DB_NAME}",
            f"DB_USER={APP_USER}",
            f"DB_PASSWORD='{password}'",
            "# Local HTTP development only; production must use SESSION_COOKIE_SECURE=true.",
            "SESSION_COOKIE_SECURE=false",
            "",
        )
    )
    with ENV_FILE.open("x", encoding="utf-8", newline="\n") as env_file:
        env_file.write(contents)


def verify_application_connection():
    sys.path.insert(0, str(PROJECT_ROOT))
    from app import create_app
    from app.db import get_db

    app = create_app()
    with app.app_context():
        connection = get_db()
        connection.ping(reconnect=False, attempts=1, delay=0)
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT 1")
            if cursor.fetchone()[0] != 1:
                raise SetupStopped("The app-user connection test returned an unexpected result.")
            cursor.execute("SHOW TABLES")
            tables = {row[0] for row in cursor.fetchall()}
        finally:
            cursor.close()

    expected_tables = {"customers", "accounts", "transactions"}
    if not expected_tables.issubset(tables):
        missing = ", ".join(sorted(expected_tables - tables))
        raise SetupStopped(f"The database connection works, but required tables are missing: {missing}.")
    return sorted(expected_tables)


def main():
    check_prerequisites()
    root_password = prompt_password("Enter the MySQL root password (input is hidden): ")
    connection = connect_as_root(root_password)
    root_password = None

    try:
        check_existing_objects(connection)
        app_password = prompt_app_password()
        print("Creating the NexaBank database and tables from database/schema.sql...")
        create_database_and_tables(connection)
        print("Creating the restricted application user...")
        create_application_user(connection, app_password)
    except mysql.connector.Error as error:
        code = f" MySQL error {error.errno}." if error.errno else ""
        state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
        raise SetupStopped(
            "MySQL reported an error while setting up NexaBank."
            + code
            + state
            + " No existing database or customer data was deleted."
        )
    finally:
        connection.close()

    write_environment(app_password)
    app_password = None
    tables = verify_application_connection()
    print("Flask successfully connected using the restricted account.")
    print("Verified tables: " + ", ".join(tables))
    print("Connection: 127.0.0.1:3306/nexabank")
    print("A new .env file was created and is excluded by .gitignore.")


if __name__ == "__main__":
    try:
        main()
    except SetupStopped as error:
        print(f"Setup stopped: {error}")
        raise SystemExit(1)
    except mysql.connector.Error as error:
        code = f" MySQL error {error.errno}." if error.errno else ""
        state = f" SQLSTATE {error.sqlstate}." if error.sqlstate else ""
        print(
            "Setup failed during the connection test."
            + code
            + state
            + " No password was displayed. Review local MySQL status before retrying."
        )
        raise SystemExit(1)
