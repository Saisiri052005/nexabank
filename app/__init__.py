import os

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_wtf.csrf import CSRFProtect

from app.db import close_db, init_db
from app.formatting import format_inr

csrf = CSRFProtect()


def session_cookie_secure_setting():
    environment = os.getenv("FLASK_ENV", "production").strip().lower()
    value = os.getenv("SESSION_COOKIE_SECURE", "true").strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError("SESSION_COOKIE_SECURE must be set to true or false.")
    if value == "false" and environment != "development":
        raise RuntimeError(
            "SESSION_COOKIE_SECURE=false is allowed only when FLASK_ENV=development."
        )
    return value == "true"


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    session_cookie_secure = session_cookie_secure_setting()
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        DB_HOST=os.getenv("DB_HOST"),
        DB_PORT=os.getenv("DB_PORT", "3306"),
        DB_NAME=os.getenv("DB_NAME"),
        DB_USER=os.getenv("DB_USER"),
        DB_PASSWORD=os.getenv("DB_PASSWORD"),
        CURRENCY_CODE="INR",
        CURRENCY_SYMBOL="₹",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=session_cookie_secure,
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
    )
    if test_config:
        app.config.update(test_config)

    required = ("SECRET_KEY", "DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [key for key in required if not app.config.get(key)]
    if missing and not app.config.get("TESTING"):
        raise RuntimeError(
            "Missing required configuration: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and configure it."
        )

    csrf.init_app(app)
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db)
    app.add_template_filter(format_inr, "inr")

    @app.errorhandler(mysql.connector.Error)
    def handle_database_error(error):
        app.logger.error(
            "MySQL request failed (errno=%s, sqlstate=%s)",
            getattr(error, "errno", None),
            getattr(error, "sqlstate", None),
        )
        return render_template("errors/database.html"), 503

    from app.routes.auth import auth_bp
    from app.routes.banking import banking_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(banking_bp)

    return app
