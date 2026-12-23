from contextlib import contextmanager

import mysql.connector
from flask import current_app, g


@contextmanager
def transaction(options):
    connection = mysql.connector.connect(**options)
    try:
        # A locking read may wait behind another registration. Subsequent
        # counts must see the transaction that just released the event lock.
        connection.start_transaction(isolation_level="READ COMMITTED")
        with connection.cursor(dictionary=True, buffered=True) as cursor:
            yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def execute(sql, args=()):
    g.cursor.execute(sql, args)
    return g.cursor


def one(sql, args=()):
    return execute(sql, args).fetchone()


def rows(sql, args=()):
    return execute(sql, args).fetchall()
