import threading

import click
import mysql.connector
from flask import current_app, g
from mysql.connector import pooling


def get_pool():
    app = current_app._get_current_object()
    pool = app.extensions.get("mysql_pool")
    if pool is None:
        lock = app.extensions.setdefault("mysql_pool_lock", threading.Lock())
        with lock:
            pool = app.extensions.get("mysql_pool")
            if pool is None:
                pool = pooling.MySQLConnectionPool(
                    pool_name=f"nexabank_{id(app)}",
                    pool_size=5,
                    pool_reset_session=True,
                    host=app.config["DB_HOST"],
                    port=int(app.config["DB_PORT"]),
                    database=app.config["DB_NAME"],
                    user=app.config["DB_USER"],
                    password=app.config["DB_PASSWORD"],
                    autocommit=False,
                )
                app.extensions["mysql_pool"] = pool
    return pool


def get_db():
    if "db_connection" not in g:
        g.db_connection = get_pool().get_connection()
    return g.db_connection


def close_db(_error=None):
    connection = g.pop("db_connection", None)
    if connection is not None:
        if connection.is_connected():
            connection.rollback()
        connection.close()


@click.command("init-db")
def init_db():
    """Check that the configured MySQL database is reachable."""
    connection = get_db()
    connection.ping(reconnect=True, attempts=1, delay=0)
    click.echo("MySQL connection successful.")


def dictionary_cursor(connection):
    return connection.cursor(dictionary=True)


def rollback_quietly(connection):
    try:
        connection.rollback()
    except mysql.connector.Error:
        current_app.logger.exception("Failed to roll back a database transaction")
