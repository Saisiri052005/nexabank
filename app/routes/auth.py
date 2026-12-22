import re
import secrets
from decimal import Decimal

import mysql.connector
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import dictionary_cursor, get_db, rollback_quietly

auth_bp = Blueprint("auth", __name__)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
REGISTRATION_NOTICE = "Your request was received. Try signing in or review your details."


def generate_account_number():
    return str(secrets.randbelow(900_000_000_000) + 100_000_000_000)


@auth_bp.route("/register", methods=("GET", "POST"))
def register():
    if session.get("customer_id"):
        return redirect(url_for("banking.dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip() or None
        password = request.form.get("password", "")
        confirmation = request.form.get("password_confirmation", "")

        if not full_name or len(full_name) > 120:
            flash("Enter your name (up to 120 characters).", "danger")
        elif not EMAIL_PATTERN.fullmatch(email) or len(email) > 254:
            flash("Enter a valid email address.", "danger")
        elif phone and len(phone) > 32:
            flash("Phone number must be 32 characters or fewer.", "danger")
        elif len(password) < 12:
            flash("Choose a password with at least 12 characters.", "danger")
        elif password != confirmation:
            flash("The password confirmation does not match.", "danger")
        else:
            connection = get_db()
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "INSERT INTO customers (full_name, email, phone, password_hash) VALUES (%s, %s, %s, %s)",
                    (full_name, email, phone, generate_password_hash(password)),
                )
                customer_id = cursor.lastrowid

                for _ in range(5):
                    try:
                        cursor.execute(
                            "INSERT INTO accounts (customer_id, account_number, balance) VALUES (%s, %s, %s)",
                            (customer_id, generate_account_number(), Decimal("0.00")),
                        )
                        break
                    except mysql.connector.IntegrityError as error:
                        if error.errno != 1062:
                            raise
                else:
                    raise RuntimeError("Could not allocate a unique account number after several attempts.")

                connection.commit()
                session.clear()
                flash(REGISTRATION_NOTICE, "info")
                return redirect(url_for("auth.login"))
            except mysql.connector.IntegrityError as error:
                rollback_quietly(connection)
                if error.errno == 1062:
                    session.clear()
                    flash(REGISTRATION_NOTICE, "info")
                    return redirect(url_for("auth.login"))
                else:
                    current_app.logger.exception("Registration database constraint failed")
                    flash("We couldn't create your account. Please try again.", "danger")
            except (mysql.connector.Error, RuntimeError):
                rollback_quietly(connection)
                current_app.logger.exception("Registration failed")
                flash("We couldn't create your account. Please try again.", "danger")
            finally:
                cursor.close()

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=("GET", "POST"))
def login():
    if session.get("customer_id"):
        return redirect(url_for("banking.dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        connection = get_db()
        cursor = dictionary_cursor(connection)
        cursor.execute(
            "SELECT id, password_hash FROM customers WHERE email = %s",
            (email,),
        )
        customer = cursor.fetchone()
        cursor.close()

        if customer is None or not check_password_hash(customer["password_hash"], password):
            flash("Email or password is incorrect.", "danger")
        else:
            session.clear()
            session["customer_id"] = customer["id"]
            session.permanent = True
            flash("Welcome back to NEXABANK.", "success")
            return redirect(url_for("banking.dashboard"))

    return render_template("auth/login.html")


@auth_bp.post("/logout")
def logout():
    session.clear()
    flash("You have been securely signed out.", "info")
    return redirect(url_for("auth.login"))
