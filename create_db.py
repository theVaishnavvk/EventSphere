"""Provision a new schema or check a previously initialized one."""
import argparse
from getpass import getpass

import mysql.connector
from werkzeug.security import generate_password_hash

from config import ROOT, identifier, settings
from db import transaction

BASE_TABLES = {"users", "organizer_profiles", "events", "participants"}
TABLES = BASE_TABLES | {"student_profiles"}


def initialize(options, *, existing_database=False):
    server = options.copy()
    name = identifier(server["database"])
    if not existing_database:
        server.pop("database")
    with mysql.connector.connect(**server) as conn, conn.cursor(buffered=True) as cur:
        if not existing_database:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {name} CHARACTER SET utf8mb4")
            cur.execute(f"USE {name}")
        cur.execute("SHOW TABLES")
        existing = {row[0] for row in cur}
        if existing:
            if existing not in (BASE_TABLES, TABLES):
                raise ValueError("Unrecognized database. Choose a fresh target for migration.")
            cur.execute("SELECT password_hash, session_version, event_time, registered_at "
                        "FROM users, events, participants LIMIT 0")
        # The canonical schema uses CREATE TABLE IF NOT EXISTS. A four-table
        # installation only needs the new student_profiles table.
        if existing != TABLES:
            for statement in (ROOT / "database/schema.sql").read_text("utf-8-sig").split(";"):
                if statement.strip():
                    cur.execute(statement)
        cur.execute("SELECT user_id,stream,academic_year,roll_number,phone,photo FROM student_profiles LIMIT 0")


def seed(options, accounts):
    with transaction(options) as cur:
        for role, name, email, password in accounts:
            email = email.strip().lower()
            if role not in ("admin", "student", "organizer") or len(password.strip()) < 10:
                raise ValueError("Use a valid role and at least 10 characters for the password.")
            cur.execute("SELECT role FROM users WHERE email=%s", (email,))
            existing = cur.fetchone()
            if existing:
                if existing["role"] != role:
                    raise ValueError("Email already belongs to a different role.")
                continue
            cur.execute("INSERT INTO users(role,name,email,password_hash) VALUES(%s,%s,%s,%s)",
                        (role, name, email, generate_password_hash(password)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", help="create the initial administrator by email")
    parser.add_argument("--setup-user", help="MySQL account with schema privileges")
    parser.add_argument("--existing-database", action="store_true",
                        help="Use a database already provisioned by the provider, skipping CREATE DATABASE")
    args = parser.parse_args()
    options = settings()["DB"]
    if args.setup_user:
        options.update(user=args.setup_user, password=getpass("MySQL setup password: "))
    initialize(options, existing_database=args.existing_database)
    if args.admin:
        from accounts import valid_email
        if not valid_email(args.admin.strip().lower()):
            parser.error("Invalid administrator email")
        password = getpass("New admin password (10 to 128 characters): ")
        if password != getpass("Confirm password: ") or len(password) > 128:
            parser.error("Password mismatch or too long")
        seed(options, [("admin", "Administrator", args.admin, password)])
    print("Schema ready.")
