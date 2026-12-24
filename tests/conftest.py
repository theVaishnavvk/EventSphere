import os
import secrets
from datetime import date, timedelta

import pytest
from mysql.connector import connect

from app import create_app
from config import LOOPBACK, on_vercel, settings
from create_db import initialize, seed
from db import transaction


class Campus:
    def __init__(self):
        self.name = "college_event_test_" + secrets.token_hex(6)
        self.password = secrets.token_urlsafe(16)
        self.options = settings()
        self.options.update(TESTING=True, SECRET_KEY=secrets.token_hex(32))
        self.db = self.options["DB"]
        if on_vercel() or self.db["host"].lower() not in LOOPBACK:
            raise RuntimeError("Integration tests require a local disposable MySQL target")
        self.db.update(database=self.name, user=os.environ["TEST_DB_USER"],
                       password=os.environ["TEST_DB_PASSWORD"])
        server = self.db.copy()
        server.pop("database")
        with connect(**server) as conn, conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE `{self.name}` CHARACTER SET utf8mb4")
        initialize(self.db)
        self.app = create_app(self.options)
        names = ["Admin", "Organizer", "Other", "Student", "Second", "Third"]
        self.accounts = [(role, name, name.lower()+"@example.edu", self.password)
                         for role, name in zip(["admin", "organizer", "organizer"] + ["student"]*3, names)]
        seed(self.db, self.accounts)
        self.future = str(date.today() + timedelta(days=10))
        self.past = str(date.today() - timedelta(days=10))
        print("MySQL test database", self.name)

    def sql(self, query, args=()):
        with transaction(self.db) as cur:
            cur.execute(query, args)
            return cur.fetchall() if cur.with_rows else cur.lastrowid

    def scalar(self, query, args=()):
        return next(iter(self.sql(query, args)[0].values()))

    def form(self, **values):
        return dict(dict(title="Campus concert", location="Main Hall", description="Live music",
                         date=self.future, time="09:05", end_time="10:05", max_participants=8, status="upcoming"), **values)

    def event(self, **values):
        data = self.form(**values)
        return self.sql("""INSERT INTO events(title,event_date,event_time,description,location,
                         max_participants,status,organizer_id,created_by)
                         VALUES(%s,%s,%s,%s,%s,%s,%s,%s,1)""",
                        tuple(data[k] for k in ("title", "date", "time", "description", "location",
                                                "max_participants", "status")) + (data.get("organizer_id", 2),))

    def login(self, uid=1):
        role, _, email, password = self.accounts[uid-1]
        client = self.app.test_client()
        client.get("/login")
        result = self.post(client, "/login", role=role, email=email, password=password)
        assert result.status_code == 302
        assert client.get(result.location).status_code == 200
        return client

    def post(self, client, path, **data):
        with client.session_transaction() as session:
            token = session.get("_csrf")
        if not token:
            client.get("/login")
            with client.session_transaction() as session:
                token = session["_csrf"]
        return client.post(path, data=dict(data, csrf_token=token))


@pytest.fixture(scope="module")
def campus():
    return Campus()
