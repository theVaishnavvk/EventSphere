"""Credential-free unit and Playwright workflow checks across all roles and features."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from threading import Thread

import pytest
from bs4 import BeautifulSoup
from flask import g
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

import accounts
import app as app_module
import db as db_module
import events as events_module
import notifications as notifications_module
import scheduling as scheduling_module
from app import create_app


@pytest.fixture
def unit_app(monkeypatch):
    monkeypatch.setenv("VERCEL", "0")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "3306")
    monkeypatch.setenv("DB_NAME", "college_event_unit")
    monkeypatch.setenv("DB_USER", "unit_user")
    monkeypatch.setenv("DB_PASSWORD", "unit_password")
    monkeypatch.setenv("SECRET_KEY", "a" * 64)
    return create_app()


def test_campus_pulse_and_fallback(unit_app, monkeypatch):
    today = date(2026, 12, 24)
    with unit_app.test_request_context("/"):
        monkeypatch.setattr(events_module, "planner_ready", lambda: True)
        monkeypatch.setattr(events_module, "one", lambda sql, args=(): (
            {"upcoming": 3, "today": 1, "this_week": 2} if "this_week" in sql else {"total": 14}
        ))

        def fake_rows(sql, args=()):
            if "HAVING remaining" in sql:
                return [{"event_id": 7, "title": "AI Workshop", "event_date": today,
                         "event_time": timedelta(hours=14), "location": "Lab 1",
                         "remaining": 2, "max_participants": 20}]
            if "ORDER BY e.event_id DESC" in sql:
                return [{"event_id": 8, "title": "Winter Hack", "event_date": today + timedelta(days=2),
                         "event_time": timedelta(hours=10), "location": "Main Hall", "status": "upcoming"}]
            if "FROM participants p" in sql:
                return [{"registered_at": datetime(2026, 12, 24, 11, 30), "event_id": 7,
                         "title": "AI Workshop", "location": "Lab 1"}]
            return []

        monkeypatch.setattr(events_module, "rows", fake_rows)
        pulse = events_module.campus_pulse()
        assert pulse["upcoming"] == 3
        assert pulse["today"] == 1
        assert pulse["this_week"] == 2
        assert pulse["registrations"] == 14
        assert pulse["limited"][0]["remaining"] == 2
        assert pulse["announced"][0]["title"] == "Winter Hack"
        assert pulse["activity"][0]["label"] == "Student registered"
        assert pulse["activity"][1]["label"] == "Event announced"

        # The five-table path uses parameterized SQL to exclude fixtures.
        monkeypatch.setattr(events_module, "planner_ready", lambda: False)
        def fallback_rows(sql, args=()):
            assert "event_schedule" not in sql and "NOT COALESCE" in sql
            assert "Robotics Lab Open House" in args and "Robotics Lab Open House" not in sql
            return fake_rows(sql, args)

        monkeypatch.setattr(events_module, "rows", fallback_rows)
        assert events_module.campus_pulse() == pulse


def test_scheduling_conflict_validation_and_staff_fields(unit_app, monkeypatch):
    day = date(2026, 12, 28)
    existing_slots = [
        {"event_id": 10, "title": "Morning Seminar", "location": "Main Hall", "organizer_id": 2}
    ]
    conflicts_logged = []
    monkeypatch.setattr(scheduling_module, "conflict", lambda other, d, s, r: conflicts_logged.append((other["event_id"], r)))
    monkeypatch.setattr(scheduling_module, "rows", lambda sql, args=(): existing_slots)

    with unit_app.test_request_context("/add_event", method="POST", data={"end_time": "10:30"}):
        g.user = {"user_id": 3, "role": "organizer"}
        with pytest.raises(ValueError, match="Venue conflict"):
            scheduling_module.validate_slot(("New Talk", "", day, "09:30", "  main   hall ", 40, "upcoming", 3), {})
        with pytest.raises(ValueError, match="Organizer conflict"):
            scheduling_module.validate_slot(("New Talk", "", day, "09:30", "Room B", 40, "upcoming", 2), {})
        assert conflicts_logged == [(10, "Venue"), (10, "Organizer")]

    with unit_app.test_request_context("/add_event", method="POST", data={"end_time": "09:00"}):
        with pytest.raises(ValueError, match="later than the start time"):
            scheduling_module.validate_slot(("Bad Time", "", day, "09:30", "Room B", 40, "upcoming", 3), {})

    monkeypatch.setattr(scheduling_module, "rows", lambda sql, args=(): [])
    with unit_app.test_request_context("/add_event", method="POST", data={"end_time": "11:30"}):
        assert scheduling_module.validate_slot(("Compatible", "", day, "10:30", "Room B", 40, "upcoming", 3), {}) == "11:30"


def test_notifications_event_saved_scope(unit_app, monkeypatch):
    calls = []
    executed = []
    monkeypatch.setattr(notifications_module, "execute", lambda sql, args=(): executed.append((sql, args)))
    monkeypatch.setattr(notifications_module, "deliver",
                        lambda eid, kind, title, msg, audience, args=(), key=None:
                        calls.append((eid, kind, title, audience, args, key)))

    base = {
        "event_id": 5, "title": "Code Sprint", "description": "Bring laptops",
        "starts": datetime(2026, 12, 29, 10, 0), "end_time": timedelta(hours=13),
        "status": "upcoming", "location": "Lab A", "organizer_id": 2,
        "max_participants": 50, "demo_key": None, "bookable": True,
    }
    with unit_app.test_request_context("/"):
        g.user = {"user_id": 1, "role": "admin"}
        notifications_module.event_saved(base, {})
        assert calls[-1][1] == "created"
        assert "student" in calls[-1][3] and "admin" in calls[-1][3]

        updated = dict(base, location="Auditorium")
        notifications_module.event_saved(updated, base)
        assert calls[-1][1] == "updated"
        assert "u.role='organizer' AND u.user_id=%s" in calls[-1][3]
        assert calls[-1][4] == (5, 2)
        assert any("kind='reminder'" in sql for sql, _ in executed)


def test_all_roles_and_browser_mocked_flows(unit_app, monkeypatch):
    """Exercise all roles, nav links, Campus Pulse, scheduling preview, and bell dropdown in Chrome."""
    today = date.today()
    future = today + timedelta(days=3)
    users = {
        1: {"user_id": 1, "name": "Admin User", "email": "admin@example.edu", "role": "admin", "active": 1, "session_version": 1},
        2: {"user_id": 2, "name": "Org User", "email": "org@example.edu", "role": "organizer", "active": 1, "session_version": 1},
        4: {"user_id": 4, "name": "Student User", "email": "student@example.edu", "role": "student", "active": 1, "session_version": 1},
    }
    events_data = [
        {
            "event_id": 1, "title": "Campus Robotics", "description": "Hands-on robotics",
            "event_date": future, "event_time": timedelta(hours=10), "end_time": timedelta(hours=12),
            "location": "Main Hall", "max_participants": 10, "status": "upcoming",
            "organizer_id": 2, "organizer_name": "Org User", "created_by": 1, "creator_role": "admin",
            "demo_key": None, "starts": datetime.combine(future, time(10, 0)),
            "enrolled": 8, "joined": 1, "attendance": None, "bookable": 1,
        }
    ]
    notices = [
        {"id": 101, "title": "Starts within 24 hours", "message": "Campus Robotics · Main Hall",
         "kind": "reminder", "created_at": datetime.now(), "event_id": 1, "unread": 1}
    ]

    class FakeCursor:
        def __init__(self):
            self._rows = []
            self.lastrowid = 1
            self.rowcount = 1

        def execute(self, sql, args=()):
            s = " ".join(sql.split())
            self._rows = []
            # The fixture starts in three days, outside both reminder windows.
            if s.startswith("SELECT d.event_id FROM") or "WHERE 1=0" in s:
                return
            if s.startswith("SELECT @@"):
                self._rows = [(1, 1, 1, 1)]
                return
            if "FROM users WHERE user_id=%s AND active=1 AND session_version=%s" in s:
                u = users.get(args[0])
                self._rows = [u] if u and u["session_version"] == args[1] else []
            elif "SELECT CURDATE() AS today" in s:
                self._rows = [{"today": today}]
            elif "SELECT NOW() AS local_now" in s:
                self._rows = [{"local_now": datetime.now()}]
            elif "SELECT role,COUNT(*) n FROM users GROUP BY role" in s:
                self._rows = [{"role": "admin", "n": 1}, {"role": "organizer", "n": 1}, {"role": "student", "n": 1}]
            elif "SELECT user_id,name,email FROM users WHERE role='organizer'" in s:
                self._rows = [{"user_id": 2, "name": "Org User", "email": "org@example.edu"}]
            elif "COUNT(IF(e.status='upcoming'" in s:
                self._rows = [{"upcoming": 1, "today": 0, "this_week": 1}]
            elif "SELECT COUNT(*) AS total FROM participants p JOIN events e" in s:
                self._rows = [{"total": 8}]
            elif "SELECT COUNT(*) n FROM events" in s:
                self._rows = [{"n": len(events_data)}]
            elif "HAVING remaining BETWEEN" in s:
                self._rows = [dict(events_data[0], remaining=2)]
            elif "ORDER BY e.event_id DESC LIMIT 3" in s:
                self._rows = list(events_data)
            elif "ORDER BY p.registered_at DESC, p.participant_id DESC LIMIT 4" in s:
                self._rows = [{"registered_at": datetime.now(), "event_id": 1,
                               "title": "Campus Robotics", "location": "Main Hall"}]
            elif "SELECT e.event_id,s.demo_key FROM events e JOIN event_schedule" in s:
                self._rows = []
            elif "SELECT e.*, u.name AS organizer_name" in s:
                if "WHERE e.event_id=%s" in s:
                    self._rows = [dict(events_data[0])] if args[1] == 1 else []
                else:
                    self._rows = [dict(events_data[0])]
            elif "SELECT event_id FROM events WHERE event_id=%s FOR UPDATE" in s:
                self._rows = [{"event_id": 1}]
            elif "FROM events e LEFT JOIN event_schedule s" in s and "e.event_date BETWEEN" in s:
                item = {
                    "event_id": 1, "title": "Campus Robotics", "event_date": future,
                    "event_time": timedelta(hours=10), "end_time": timedelta(hours=12),
                    "location": "Main Hall", "status": "upcoming",
                    "joined": 1 if args[0] == 4 else 0,
                }
                if "organizer_name" in s:
                    item["organizer_id"] = 2
                    item["organizer_name"] = "Org User"
                self._rows = [item]
            elif "SELECT e.event_id,e.title,e.location,TIMESTAMP(e.event_date,e.event_time) starts" in s:
                self._rows = [events_data[0]] if args[0] in (2, 4) else []
            elif "UPDATE notifications SET read_at=NOW() WHERE notification_id=%s" in s:
                for n in notices:
                    if n["id"] == args[0]:
                        n["unread"] = 0
            elif "UPDATE notifications SET read_at=NOW() WHERE user_id=%s" in s:
                for n in notices:
                    n["unread"] = 0
            elif "SELECT COUNT(*) total FROM notifications" in s:
                self._rows = [{"total": sum(n["unread"] for n in notices)}]
            elif "SELECT n.notification_id id" in s:
                self._rows = [dict(n) for n in notices]
            elif "SELECT u.user_id,u.name,u.role,u.email,u.active,p.department" in s:
                self._rows = [dict(u, department="CS" if u["role"] == "organizer" else None) for u in users.values()]
            elif "FROM users u LEFT JOIN student_profiles s" in s:
                self._rows = [{"user_id": 4, "name": "Student User", "stream": "CS",
                               "academic_year": 2, "roll_number": "CS-10", "phone": "+919876543210",
                               "email": "student@example.edu", "has_photo": 0}]

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    @contextmanager
    def fake_tx(options):
        yield FakeCursor()

    monkeypatch.setattr(accounts, "transaction", fake_tx)
    monkeypatch.setattr(db_module, "transaction", fake_tx)
    monkeypatch.setattr(app_module, "transaction", fake_tx)

    # Check template rendering across every role via test_client
    for uid, dash_path, nav_text in [
        (4, "/my_events", "My Events"),
        (2, "/organizer_dashboard", "Dashboard"),
        (1, "/admin_dashboard", "Dashboard"),
    ]:
        client = unit_app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = uid
            sess["version"] = 1
        home = client.get("/")
        assert home.status_code == 200
        soup = BeautifulSoup(home.data, "html.parser")
        assert soup.select_one("a.nav-link.active").get_text(strip=True) == "Explore"
        assert soup.select_one(".user-chip") is not None
        assert soup.select_one("section.pulse") is not None

        dash = client.get(dash_path)
        assert dash.status_code == 200
        dashboard = BeautifulSoup(dash.data, "html.parser")
        assert dashboard.select_one("a.nav-link.active").get_text(strip=True) == nav_text
        heading = dashboard.select_one("section.heading")
        if uid == 4:
            assert heading.h1.get_text(strip=True) == "My Events"
            assert users[uid]["name"] not in heading.get_text()
        else:
            assert heading.select_one(".eyebrow").get_text(strip=True) == users[uid]["name"]

        if uid in (1, 2):
            assert client.get("/add_event").status_code == 200
            assert client.get("/edit_event/1").status_code == 200
        if uid == 4:
            assert client.get("/profile").status_code == 200
        if uid == 1:
            assert client.get("/users").status_code == 200

    # Playwright Chrome check for interactive bell, countdown, live conflict preview, and mobile drawer
    server = make_server("127.0.0.1", 0, unit_app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            url = f"http://127.0.0.1:{server.server_port}"

            # Helper route to set signed session cookie via test endpoint? Use existing cookie from test_client!
            student_client = unit_app.test_client()
            with student_client.session_transaction() as sess:
                sess["user_id"] = 4
                sess["version"] = 1
            student_client.get("/")
            cookie = student_client.get_cookie("session")
            page.context.add_cookies([{"name": "session", "value": cookie.value, "url": url}])

            page.goto(url + "/")
            expect(page.locator(".pulse")).to_be_visible()
            expect(page.locator(".badge")).to_have_text("1")
            expect(page.locator("[data-start]")).to_contain_text("Starts in")
            page.locator(".bell-open").click()
            expect(page.locator("#inbox")).to_be_visible()
            page.locator(".notice-actions button").click()
            expect(page.locator(".badge")).to_be_hidden()
            page.keyboard.press("Escape")
            expect(page.locator("#inbox")).to_be_hidden()

            # Switch to Admin session and check /add_event live venue & organizer conflict preview
            admin_client = unit_app.test_client()
            with admin_client.session_transaction() as sess:
                sess["user_id"] = 1
                sess["version"] = 1
            admin_client.get("/")
            admin_cookie = admin_client.get_cookie("session")
            page.context.clear_cookies()
            page.context.add_cookies([{"name": "session", "value": admin_cookie.value, "url": url}])

            page.goto(url + "/add_event")
            page.locator("[name=date]").fill(future.isoformat())
            page.locator("[name=time]").fill("10:30")
            page.locator("[name=end_time]").fill("11:30")
            page.locator("[name=location]").fill("  main   hall ")
            expect(page.locator(".availability")).to_contain_text("Venue conflict")
            page.locator("[name=location]").fill("Seminar Room 2")
            expect(page.locator(".availability")).to_contain_text("is available for this time slot")
            page.locator("[name=organizer_id]").select_option("2")
            expect(page.locator(".availability")).to_contain_text("Organizer conflict")

            # Responsive mobile check
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            toggle = page.locator(".nav-toggle")
            expect(toggle).to_be_visible()
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "false")
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "true")
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
