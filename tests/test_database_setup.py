"""Local MySQL integration and simulated TiDB driver contracts. No cloud connections."""
import secrets
import sys
from unittest.mock import MagicMock

import mysql.connector
import pytest
from werkzeug.security import check_password_hash

import create_db
from config import identifier
from db import IntegrityConfigurationError, transaction


def mock_tidb(monkeypatch, flags):
    conn = MagicMock()
    conn.server_info = "8.0.11-TiDB"
    conn.__enter__.return_value = conn
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = flags
    monkeypatch.setattr(mysql.connector, "connect", lambda **options: conn)
    return conn, cursor


@pytest.mark.parametrize("index", range(4))
def test_disabled_enforcement_stops_before_ddl(monkeypatch, index):
    flags = [1, 1, 1, 1]
    flags[index] = 0
    _, cursor = mock_tidb(monkeypatch, flags)
    with pytest.raises(IntegrityConfigurationError):
        create_db.initialize(dict(host="localhost", database="eventsphere"), existing_database=True)
    assert cursor.execute.call_count == 1
    assert cursor.execute.call_args.args[0].startswith("SELECT @@GLOBAL.tidb_enable_check_constraint")


def test_tidb_transaction_contract(monkeypatch):
    conn, cur = mock_tidb(monkeypatch, ("ON", 1, 1, "ON"))
    with transaction({"host": "localhost"}):
        pass
    assert [call.args[0] for call in cur.execute.call_args_list][1:] == [
        "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED", "BEGIN PESSIMISTIC"]
    conn.commit.assert_called_once()
    conn.close.assert_called_once()
    cur.fetchone.return_value = (0, 1, 1, 1)
    with pytest.raises(IntegrityConfigurationError):
        with transaction({"host": "localhost"}):
            pytest.fail("Unexpected transaction")
    conn.rollback.assert_called_once()
    assert conn.close.call_count == 2


def test_cloud_setup_requires_explicit_options(monkeypatch, capsys):
    monkeypatch.setattr(create_db, "settings", lambda: {"DB": {"host": "example.tidbcloud.com", "user": "a.app"}})
    monkeypatch.setattr(mysql.connector, "connect", lambda **opts: pytest.fail("Unexpected connection"))
    for args in ([], ["--existing-database"], ["--existing-database", "--setup-user", "a.app"],
                 ["--verify-only", "--admin", "admin@example.edu"]):
        monkeypatch.setattr(sys, "argv", ["create_db.py", *args])
        with pytest.raises(SystemExit) as exc:
            create_db.main()
        assert exc.value.code == 2
        assert "error:" in capsys.readouterr().err


def fresh(campus):
    # The campus fixture checks loopback before opening any connection.
    name = "college_event_test_" + secrets.token_hex(6)
    campus.sql("CREATE DATABASE " + identifier(name))
    return dict(campus.db, database=name)


def test_existing_database_cli(campus, monkeypatch):
    opts = fresh(campus)
    monkeypatch.setattr(create_db, "settings", lambda: {"DB": opts.copy()})
    monkeypatch.setattr(sys, "argv", ["create_db.py", "--existing-database", "--admin", "Dean@example.edu"])
    password = secrets.token_urlsafe(20)
    for attempt in (password, secrets.token_urlsafe(20)):
        monkeypatch.setattr(create_db, "getpass", lambda prompt: attempt)
        create_db.main()
    create_db.initialize(opts, verify_only=True)
    with transaction(opts) as cur:
        cur.execute("SELECT * FROM users")
        user, = cur.fetchall()
        assert user["role"] == "admin" and user["email"] == "dean@example.edu"
        assert check_password_hash(user["password_hash"], password)
        cur.execute("SELECT @@SESSION.time_zone AS zone")
        assert cur.fetchone()["zone"] == "+05:30"


@pytest.mark.parametrize("old,new,problem", [
    ("CHECK (max_participants > 0)", "CHECK (max_participants >= 0)", "CHECK definitions"),
    ("UNIQUE KEY event_student", "KEY event_student", "unique keys"),
    ("REFERENCES events(event_id) ON DELETE CASCADE", "REFERENCES events(event_id) ON DELETE RESTRICT", "foreign keys"),
    ("photo MEDIUMBLOB", "photo BLOB", "column definitions"),
])
def test_reject_incompatible_tables(campus, old, new, problem):
    opts = fresh(campus)
    with transaction(opts) as cur:
        for sql in create_db.schema_statements().values():
            cur.execute(sql.replace(old, new))
    with pytest.raises(ValueError, match=problem):
        create_db.initialize(opts, existing_database=True)


def test_unknown_target_left_intact(campus):
    opts = fresh(campus)
    with transaction(opts) as cur:
        cur.execute("CREATE TABLE unrelated (v INT)")
        cur.execute("INSERT INTO unrelated VALUES(7)")
    with pytest.raises(ValueError, match="table set"):
        create_db.initialize(opts, existing_database=True)
    with transaction(opts) as cur:
        cur.execute("SHOW TABLES")
        assert len(cur.fetchall()) == 1
        cur.execute("SELECT v FROM unrelated")
        assert cur.fetchone()["v"] == 7


def test_new_constraints_and_name_search(campus):
    c = campus
    for sql in ("UPDATE users SET active=2 WHERE user_id=4",
                "INSERT INTO student_profiles(user_id,academic_year) VALUES(4,9)"):
        with pytest.raises(mysql.connector.Error) as err:
            c.sql(sql)
        assert err.value.errno == 3819
    c.sql("UPDATE users SET name=%s WHERE user_id=4", ("René",))
    admin = c.login()
    assert b"student@example.edu" in admin.get("/users", query_string={"q": "RENÉ"}).data
    assert b"student@example.edu" not in admin.get("/users", query_string={"q": "Rene"}).data


def test_verify_only_leaves_empty_database_empty(campus):
    opts = fresh(campus)
    with pytest.raises(ValueError, match="table set"):
        create_db.initialize(opts, verify_only=True)
    with transaction(opts) as cur:
        cur.execute("SHOW TABLES")
        assert cur.fetchall() == []


def test_existing_local_upgrade(campus):
    opts = fresh(campus)
    with transaction(opts) as cur:
        for table, sql in create_db.schema_statements().items():
            if table != "student_profiles":
                cur.execute(sql.replace("utf8mb4_unicode_ci", "utf8mb4_0900_as_ci"))
    create_db.initialize(opts, existing_database=True)
    create_db.initialize(opts, verify_only=True)
    with transaction(opts) as cur:
        cur.execute("SHOW FULL COLUMNS FROM users LIKE 'email'")
        assert cur.fetchone()["Collation"] == "utf8mb4_0900_as_ci"
        cur.execute("SELECT COUNT(*) AS total FROM student_profiles")
        assert cur.fetchone()["total"] == 0
