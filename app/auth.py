from functools import wraps

from flask import flash, redirect, session, url_for

from app.db import dictionary_cursor, get_db


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        customer_id = session.get("customer_id")
        if customer_id is None:
            flash("Please sign in to continue.", "info")
            return redirect(url_for("auth.login"))

        connection = get_db()
        cursor = dictionary_cursor(connection)
        cursor.execute(
            """
            SELECT c.id, c.full_name, c.email, c.phone, c.created_at,
                   a.id AS account_id, a.account_number, a.balance, a.created_at AS account_created_at
            FROM customers c
            JOIN accounts a ON a.customer_id = c.id
            WHERE c.id = %s
            """,
            (customer_id,),
        )
        customer = cursor.fetchone()
        cursor.close()
        connection.commit()
        if customer is None:
            session.clear()
            flash("Your account could not be found. Please sign in again.", "warning")
            return redirect(url_for("auth.login"))

        return view(customer=customer, **kwargs)

    return wrapped_view
