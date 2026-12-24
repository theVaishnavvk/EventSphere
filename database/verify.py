"""Read-only schema checks for the installer. Never repair drift in place."""
import re

from config import identifier

# A trailing ? means NULL is allowed. The first column is the primary key.
COLUMNS = {
    "users": dict(user_id="int", name="varchar(100)", email="varchar(254)", password_hash="varchar(255)",
                  role="enum('admin','organizer','student')", active="tinyint", session_version="int",
                  created_at="timestamp"),
    "organizer_profiles": dict(user_id="int", department="varchar(100)"),
    "student_profiles": dict(user_id="int", stream="varchar(100)?", academic_year="tinyint unsigned?",
                             roll_number="varchar(40)?", phone="varchar(16)?", photo="mediumblob?"),
    "events": dict(event_id="int", title="varchar(150)", description="text", event_date="date",
                   event_time="time?", location="varchar(150)", max_participants="int?",
                   status="enum('upcoming','ongoing','completed','cancelled','archived')",
                   created_by="int", organizer_id="int?"),
    "participants": dict(participant_id="int", event_id="int", student_id="int", registered_at="timestamp",
                         attendance="tinyint?"),
    "event_schedule": dict(event_id="int", end_time="time?", demo_key="varchar(60)?"),
    "schedule_days": dict(schedule_date="date"),
    "notifications": dict(notification_id="int", user_id="int", event_id="int?",
                          audience="enum('admin','organizer','student')", kind="varchar(24)",
                          dedupe_key="varchar(128)", title="varchar(100)", message="varchar(500)",
                          created_at="timestamp", read_at="datetime?"),
}
UNIQUE = {"users": ("email",), "participants": ("event_id", "student_id"),
          "notifications": ("user_id", "dedupe_key")}
FOREIGN = {
    ("organizer_profiles", "user_id", "users", "user_id", "RESTRICT"),
    ("student_profiles", "user_id", "users", "user_id", "CASCADE"),
    ("events", "created_by", "users", "user_id", "RESTRICT"),
    ("events", "organizer_id", "users", "user_id", "RESTRICT"),
    ("participants", "event_id", "events", "event_id", "CASCADE"),
    ("participants", "student_id", "users", "user_id", "RESTRICT"),
    ("event_schedule", "event_id", "events", "event_id", "CASCADE"),
    ("notifications", "user_id", "users", "user_id", "CASCADE"),
    ("notifications", "event_id", "events", "event_id", "CASCADE"),
}


def require(condition, description):
    if not condition:
        raise ValueError(f"Incompatible database: {description}. No automatic repair will be attempted.")


def verify_columns(cur, table):
    cur.execute("SHOW FULL COLUMNS FROM " + identifier(table))
    fields = {}
    for name, kind, collation, nullable, _, default, extra, *_ in cur.fetchall():
        kind = re.sub(r"^(int|tinyint)\(\d+\)", r"\1", kind)
        fields[name] = kind + ("?" if nullable == "YES" else "")
        label = f"{table}.{name}"
        auto = name == next(iter(COLUMNS[table])) and table in {"users", "events", "participants", "notifications"}
        require(("auto_increment" in extra.lower()) == auto, label + " AUTO_INCREMENT")
        expected = {"active": "1", "session_version": "1", "created_at": "current_timestamp",
                    "registered_at": "current_timestamp"}.get(name)
        actual = str(default).lower().removesuffix("()") if default is not None else None
        require(actual == expected, label + " default")
        if kind.startswith(("varchar", "enum", "text")):
            require(collation and collation.startswith("utf8mb4_"), label + " charset")
        if name == "email":
            require(collation in {"utf8mb4_unicode_ci", "utf8mb4_0900_as_ci"}, label + " collation")
    require(fields == COLUMNS[table], table + " column definitions")


def verify_indexes(cur, table):
    cur.execute("SHOW INDEX FROM " + identifier(table))
    keys = {}
    for _, non_unique, key, seq, column, _, _, prefix, *_ in cur.fetchall():
        if not non_unique:
            require(prefix is None, table + " partial unique index")
            keys.setdefault(key, {})[seq] = column
    primary = next(iter(COLUMNS[table]))
    require(keys.pop("PRIMARY", {}) == {1: primary}, table + " primary key")
    actual = [tuple(cols[n] for n in sorted(cols)) for cols in keys.values()]
    require(actual == ([UNIQUE[table]] if table in UNIQUE else []), table + " unique keys")
    if table == "notifications":
        cur.execute("SHOW INDEX FROM notifications")
        indexes = {}
        for row in cur.fetchall():
            indexes.setdefault(row[2], {})[row[3]] = row[4]
        require(indexes.get("inbox") == {1:"user_id", 2:"read_at", 3:"notification_id"}
                and indexes.get("event_notices") == {1:"event_id", 2:"kind"}, "notification indexes")


def checks(ddl):
    # SHOW CREATE adds quotes, character introducers and redundant parentheses.
    result = []
    for line in ddl.splitlines():
        if re.search(r"\bCHECK\s*\(", line, re.I):
            require(not re.search(r"NOT\s+ENFORCED", line, re.I), "unenforced CHECK")
            expr = re.split(r"\bCHECK\s*", line, flags=re.I)[1].rstrip(" ,")
            expr = re.sub(r"[\s()\x60]|_utf8mb4", "", expr.lower()).replace("!=", "<>")
            result.append(expr)
    return sorted(result)


def verify_schema(cur, tables, statements):
    for table in sorted(tables):
        verify_columns(cur, table)
        verify_indexes(cur, table)
        cur.execute("SHOW CREATE TABLE " + identifier(table))
        ddl = cur.fetchone()[1]
        require("engine=innodb" in ddl.lower(), table + " engine")
        require(checks(ddl) == checks(statements[table]), table + " CHECK definitions")

    cur.execute("""SELECT k.table_name,k.column_name,k.referenced_table_name,k.referenced_column_name,
                          r.delete_rule,k.referenced_table_schema=DATABASE(),r.update_rule
                   FROM information_schema.key_column_usage k
                   JOIN information_schema.referential_constraints r
                     ON k.constraint_schema=r.constraint_schema AND k.table_name=r.table_name
                     AND k.constraint_name=r.constraint_name
                   WHERE k.table_schema=DATABASE() AND k.referenced_table_name IS NOT NULL""")
    actual = set()
    for table, column, target, key, delete, local, update in cur.fetchall():
        require(local and update in {"RESTRICT", "NO ACTION"}, table + " foreign key scope")
        actual.add((table, column, target, key, "RESTRICT" if delete == "NO ACTION" else delete))
    require(actual == {fk for fk in FOREIGN if fk[0] in tables}, "foreign keys or delete rules")
