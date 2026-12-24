from contextlib import contextmanager

import mysql.connector
from flask import current_app, g

from config import tidb_cloud


class IntegrityConfigurationError(mysql.connector.DatabaseError):
    """Required database enforcement is unavailable."""


def is_tidb(connection, options):
    return tidb_cloud(options["host"]) or "tidb" in (connection.server_info or "").lower()


def require_tidb_integrity(cursor):
    """Check provider policy without changing cluster-wide variables."""
    flags = ("GLOBAL.tidb_enable_check_constraint", "GLOBAL.tidb_enable_foreign_key",
             "SESSION.foreign_key_checks", "SESSION.tidb_constraint_check_in_place_pessimistic")
    cursor.execute("SELECT " + ", ".join("@@" + flag for flag in flags))
    for flag, value in zip(flags, cursor.fetchone(), strict=True):
        if str(value).upper() not in {"1", "ON", "TRUE"}:
            raise IntegrityConfigurationError(f"Required TiDB setting is off: {flag}")


@contextmanager
def transaction(options):
    connection = mysql.connector.connect(**options)
    try:
        # A locking read may wait behind another registration. Subsequent
        # counts must see the transaction that just released the event lock.
        if is_tidb(connection, options):
            with connection.cursor(buffered=True) as setup:
                require_tidb_integrity(setup)
                setup.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                setup.execute("BEGIN PESSIMISTIC")
        else:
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


def planner_ready():
    """Check the runtime account once per request. A migration takes effect on reload."""
    if "planner_issue" not in g:
        try:
            # Resolve columns and privileges without reading or locking any records.
            rows("""SELECT s.event_id,s.end_time,s.demo_key,d.schedule_date,
                           n.notification_id,n.audience,n.dedupe_key,n.read_at
                    FROM event_schedule s, schedule_days d, notifications n WHERE 1=0""")
        except mysql.connector.Error as exc:
            issue = {1146: "migration", 1142: "access", 1143: "access", 1054: "schema"}.get(exc.errno)
            if not issue:
                raise
            current_app.logger.error("Planner unavailable. MySQL error number %s", exc.errno)
            g.planner_issue = issue
        else:
            g.planner_issue = None
    return g.planner_issue is None
