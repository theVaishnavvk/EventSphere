"""Create a fresh EventSphere schema or inspect an existing one without replacing data."""
import argparse
from getpass import getpass
import re

import mysql.connector
from werkzeug.security import generate_password_hash

from accounts import valid_email
from config import LOOPBACK, ROOT, identifier, settings
from database.verify import COLUMNS, require, verify_schema
from db import IntegrityConfigurationError, is_tidb, require_tidb_integrity, transaction

TABLES = set(COLUMNS)
CALENDAR_TABLES = {"schedule_days", "event_schedule", "notifications"}
PREVIOUS = TABLES - CALENDAR_TABLES


def schema_statements():
    statements = {}
    for statement in (ROOT / "database/schema.sql").read_text("utf-8-sig").split(";"):
        if not statement.strip():
            continue
        match = re.match(r"\s*CREATE TABLE IF NOT EXISTS (\w+) \(", statement)
        if not match or match[1] in statements:
            raise ValueError("Unexpected statement in database/schema.sql")
        statements[match[1]] = statement.strip()
    require(set(statements) == TABLES, "schema file")
    return statements


def initialize(options, *, existing_database=False, verify_only=False, calendar_upgrade=False):
    statements = schema_statements()
    server = options.copy()
    name = identifier(server["database"])
    create_database = not (existing_database or verify_only)
    if create_database:
        server.pop("database")
    with mysql.connector.connect(**server) as conn, conn.cursor(buffered=True) as cur:
        if is_tidb(conn, options):
            require_tidb_integrity(cur)
        cur.execute("""SELECT @@SESSION.foreign_key_checks, @@SESSION.time_zone, @@SESSION.sql_mode,
                              _utf8mb4'A' COLLATE utf8mb4_unicode_ci = _utf8mb4'a'""")
        fk, zone, modes, case_insensitive = cur.fetchone()
        require(str(fk).upper() in {"1", "ON", "TRUE"}, "foreign key checks")
        require(zone == "+05:30" and case_insensitive == 1, "time zone or collation")
        require(set(options["sql_mode"].split(",")) <= set(modes.split(",")), "SQL mode")
        if create_database:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {name} CHARACTER SET utf8mb4")
            cur.execute(f"USE {name}")
        cur.execute("SHOW FULL TABLES")
        objects = cur.fetchall()
        existing = {row[0] for row in objects}
        require(all(row[1] == "BASE TABLE" for row in objects), "unexpected view")
        local = options["host"].lower() in LOOPBACK
        upgrade = (not verify_only and existing <= TABLES and
                   ((local and PREVIOUS - {"student_profiles"} <= existing)
                    or (calendar_upgrade and PREVIOUS <= existing)))
        if calendar_upgrade:
            require(upgrade, "expected a verified existing installation")
        if existing or verify_only:
            require(existing == TABLES or upgrade, "unexpected or incomplete table set")
            verify_schema(cur, existing, statements)
        if not verify_only and existing != TABLES:
            # Create missing tables only after verifying all existing definitions.
            for table, statement in statements.items():
                if table not in existing:
                    cur.execute(statement)
            verify_schema(cur, TABLES, statements)
    if not verify_only and (calendar_upgrade or (existing and upgrade and existing != TABLES)):
        from upgrade_calendar import tag_examples
        tag_examples(options)


def seed(options, accounts):
    with transaction(options) as cur:
        for role, name, email, password in accounts:
            email = email.strip().lower()
            if role not in ("admin", "student", "organizer") or not valid_email(email):
                raise ValueError("Use a valid role and email address.")
            if len(password.strip()) < 10 or len(password) > 128:
                raise ValueError("Use a password of 10 to 128 characters.")
            cur.execute("SELECT role FROM users WHERE email=%s", (email,))
            existing = cur.fetchone()
            if existing:
                if existing["role"] != role:
                    raise ValueError("Email already belongs to a different role.")
                continue
            cur.execute("INSERT INTO users(role,name,email,password_hash) VALUES(%s,%s,%s,%s)",
                        (role, name, email, generate_password_hash(password)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", help="create the initial administrator by email")
    parser.add_argument("--setup-user", help="database username with schema privileges")
    parser.add_argument("--existing-database", action="store_true", help="skip CREATE DATABASE")
    parser.add_argument("--verify-only", action="store_true", help="read-only checks of all tables")
    args = parser.parse_args()
    options = settings()["DB"]
    if args.admin and (args.verify_only or not valid_email(args.admin.strip().lower())):
        parser.error("Use a valid --admin email only during setup.")
    if options["host"].lower() not in LOOPBACK and not args.verify_only:
        if not args.existing_database or not args.setup_user or args.setup_user == options["user"]:
            parser.error("Remote setup requires --existing-database and a separate --setup-user.")
    if args.setup_user:
        options.update(user=args.setup_user, password=getpass("Database setup password: "))
    initialize(options, existing_database=args.existing_database, verify_only=args.verify_only)
    if args.admin:
        password = getpass("New admin password (10 to 128 characters): ")
        if password != getpass("Confirm password: "):
            parser.error("Passwords do not match.")
        seed(options, [("admin", "Administrator", args.admin, password)])
    print("Schema verified." if args.verify_only else "Schema ready. Existing accounts were preserved.")


if __name__ == "__main__":
    try:
        main()
    except (IntegrityConfigurationError, ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    except mysql.connector.Error as exc:
        raise SystemExit(f"Database operation failed ({exc.errno}). Check TLS, privileges and schema.") from None
