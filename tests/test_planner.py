import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from copy import copy

import pytest
from mysql.connector import ProgrammingError
from bs4 import BeautifulSoup

from app import create_app
from config import ROOT, identifier
from create_db import initialize, schema_statements, seed, PREVIOUS
from db import transaction
from demo import EVENTS


@pytest.mark.parametrize("method", ["python", "sql_editor"])
def test_calendar_during_upgrade(campus, method):
    c = copy(campus)
    name = "college_event_test_" + secrets.token_hex(6)
    c.sql("CREATE DATABASE " + identifier(name))
    c.db = dict(c.db, database=name)
    c.app = create_app(dict(c.options, DB=c.db))
    for table, sql in schema_statements().items():
        if table in PREVIOUS:
            c.sql(sql)
    seed(c.db, c.accounts)
    eid = c.event(description="Hidden from the month API")
    title, desc, start, location, cap = EVENTS[0]
    c.event(title=title, description=desc, time=start, location=location, max_participants=cap)
    guest, org, student, admin = c.app.test_client(), c.login(2), c.login(4), c.login()
    pulse = BeautifulSoup(guest.get("/").data, "html.parser").select_one(".pulse")
    assert title not in pulse.get_text()
    assert pulse.select_one(".pulse-num").get_text(strip=True) == "1"
    month = "/calendar?month=" + c.future[:7]
    for client in (guest, student, org, admin):
        assert client.get("/").status_code == 200
        assert client.get(f"/event_details/{eid}").status_code == 200
        data = client.get(month).get_json()
        assert data["issue"] == "migration" and not data["availability"]
        assert [e["event_id"] for e in data["events"]] == [eid]
        assert "description" not in data["events"][0]
    assert c.post(org, "/add_event", **c.form()).status_code == 503
    assert c.post(admin, f"/edit_event/{eid}", **c.form()).status_code == 503
    assert c.post(student, "/notifications").status_code == 503
    assert c.post(student, f"/register_event/{eid}").status_code == 302
    assert student.get(month).get_json()["events"][0]["joined"]
    assert not guest.get(month).get_json()["events"][0]["joined"]
    assert org.get(f"/participants/{eid}").status_code == 200
    assert c.scalar("SELECT COUNT(*) FROM events") == 2
    assert len(c.sql("SHOW TABLES")) == 5
    if method == "sql_editor":
        script = (ROOT / "database/upgrade_calendar.sql").read_text(encoding="utf-8")
        for _ in range(2):
            with transaction(c.db) as cur:
                for sql in script.split(";"):
                    if sql.strip():
                        cur.execute(sql)
                result = cur.fetchone()
                assert result["expected_tables_present"] == 8
                assert result["events_kept"] == 2
                assert result["registrations"] == result["fictional_events"] == 1
        initialize(c.db, verify_only=True)
    else:
        initialize(c.db, existing_database=True, calendar_upgrade=True)
    assert guest.get(month).get_json()["availability"]
    assert student.get(month).get_json()["events"][0]["joined"]
    assert org.get("/add_event").status_code == 200
    assert c.post(student, "/notifications").status_code == 200


@pytest.mark.parametrize("errno,issue", [(1142, "access"), (1054, "schema"), (2006, None)])
def test_planner_runtime_errors(campus, monkeypatch, errno, issue):
    import db
    original = db.rows

    def limited(sql, args=()):
        if "WHERE 1=0" in sql:
            raise ProgrammingError(errno=errno)
        return original(sql, args)

    monkeypatch.setattr(db, "rows", limited)
    guest = campus.app.test_client()
    response = guest.get("/calendar?month=" + campus.future[:7])
    if issue:
        assert response.get_json()["issue"] == issue
        assert guest.get("/").status_code == 200
    else:
        assert response.status_code == 503


def test_existing_installation(campus):
    c = campus
    name = "college_event_test_" + secrets.token_hex(6)
    c.sql("CREATE DATABASE " + identifier(name))
    opts = dict(c.db, database=name)
    with transaction(opts) as cur:
        for table, sql in schema_statements().items():
            if table in PREVIOUS:
                cur.execute(sql)
        cur.execute("INSERT INTO users(name,email,password_hash,role) VALUES('A','a@example.edu','x','admin')")
        title, desc, start, location, cap = EVENTS[0]
        cur.execute("""INSERT INTO events(title,description,event_date,event_time,location,max_participants,status,created_by)
                       VALUES(%s,%s,CURDATE(),%s,%s,%s,'upcoming',1)""", (title,desc,start,location,cap))
        cur.execute("SELECT * FROM events")
        old = cur.fetchall()
    for _ in range(2):
        initialize(opts, existing_database=True, calendar_upgrade=True)
    initialize(opts, verify_only=True)
    with transaction(opts) as cur:
        cur.execute("SELECT * FROM events")
        assert cur.fetchall() == old
        cur.execute("SELECT end_time,demo_key FROM event_schedule")
        assert cur.fetchall() == [{"end_time":None, "demo_key":"seed-0"}]


def sync(c, client, **data):
    response = c.post(client, "/notifications", **data)
    assert response.status_code == 200
    return response.get_json()


def test_parallel_create_and_venue(campus):
    c = campus
    org, other, admin = c.login(2), c.login(3), c.login()
    date = str(c.scalar("SELECT CURDATE()") + timedelta(days=36))
    barrier = Barrier(2)
    def create(client):
        barrier.wait(timeout=10)
        return c.post(client, "/add_event", **c.form(date=date, location="Music Hall"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(create, (org,other)))
    assert sorted(r.status_code for r in responses) == [200,302]
    assert c.scalar("SELECT COUNT(*) FROM events WHERE event_date=%s", (date,)) == 1
    event = c.sql("SELECT * FROM events WHERE event_date=%s", (date,))[0]
    owner, second = (org,other) if event["organizer_id"]==2 else (other,org)
    for client, location, reason in [(owner,"Other room","Organizer"),(second," MUSIC    hall ","Venue")]:
        result = c.post(client,"/add_event", **c.form(date=date,location=location,time="09:30"))
        assert (reason+" conflict").encode() in result.data
        assert any(n["kind"]=="conflict" for n in sync(c,client)["items"])
    assert any(n["kind"]=="conflict" for n in sync(c,admin)["items"])
    assert c.post(second,"/add_event",**c.form(date=date,location="Other room")).status_code == 302
    assert c.post(owner,"/add_event",**c.form(date=date,location="Music Hall",time="10:05",end_time="11:15")).status_code == 302
    assert b"later than" in c.post(owner,"/add_event",**c.form(date=date,end_time="08:00")).data
    assert b"end time" in c.post(owner,"/add_event",**c.form(date=date,end_time="")).data
    assert b"valid date" in c.post(owner,"/add_event",**c.form(date="2098-1-1")).data
    edit = f"/edit_event/{event['event_id']}"
    assert c.post(owner,edit,**c.form(date=date,location="Music Hall")).status_code == 302
    assert b"conflict" in c.post(owner,edit,**c.form(date=date,location="Other room")).data
    assert c.post(owner,edit,**c.form(date=date,location="Music Hall",status="cancelled")).status_code==302
    assert c.post(owner,"/add_event",**c.form(date=date,location="Music Hall")).status_code==302


def test_month_and_demo_scope(campus):
    c = campus
    student, guest = c.login(4), c.app.test_client()
    day = c.scalar("SELECT CURDATE()") + timedelta(days=110)
    first = day.replace(day=1)
    for state in ["archived","cancelled","completed","ongoing"]:
        c.event(title=state,date=str(first),status=state)
    eid = c.event(title="Visible",date=str(first))
    c.event(title="Previous",date=str(first-timedelta(days=1)))
    c.event(title="Next",date=str(first+timedelta(days=32)))
    c.post(student, f"/register_event/{eid}")
    demo = c.event(title="Imaginary",date=str(first),location="Studio",time="13:00")
    c.sql("INSERT INTO event_schedule(event_id,demo_key) VALUES(%s,'seed-0')",(demo,))
    assert c.post(c.login(2),"/add_event",**c.form(date=str(first),location="Studio",time="13:00",end_time="14:00")).status_code==302
    url = "/calendar?month=" + str(first)[:7]
    data = student.get(url).get_json()["events"]
    assert {e["title"] for e in data} == {"Visible","ongoing","completed","Campus concert"}
    assert [e["event_id"] for e in data if e["joined"]] == [eid]
    assert all(not e["joined"] for e in guest.get(url).get_json()["events"])
    assert guest.get("/calendar?month=2027-13").status_code == 400
    assert guest.get("/calendar?month=2027-01%27").status_code == 400
    # A legacy booking with no end still blocks its known start.
    assert b"conflict" in c.post(c.login(3),"/add_event",**c.form(date=str(first))).data


def test_reminders_read_scope_and_changes(campus):
    c = campus
    admin, org, other, student, peer = [c.login(u) for u in (1,2,3,4,5)]
    now = c.scalar("SELECT NOW()")
    start = now + timedelta(hours=4)
    def details(at, **kw):
        return c.form(title="Night sky",date=str(at.date()),time=at.strftime("%H:%M"),
                      end_time=(at+timedelta(minutes=5)).strftime("%H:%M"),location="Observatory",**kw)
    if start.hour==23:
        start += timedelta(hours=1)
    assert c.post(org,"/add_event",**details(start)).status_code==302
    eid = c.scalar("SELECT event_id FROM events WHERE title='Night sky'")
    def notices(client):
        return [n for n in sync(c, client)["items"] if n["url"]==f"/event_details/{eid}"]
    def kinds(client):
        return [n["kind"] for n in notices(client)]
    assert "created" in kinds(student) and "created" in kinds(admin)
    assert "reminder" not in kinds(student)
    assert "reminder" in kinds(org)
    assert c.post(student,f"/register_event/{eid}").status_code == 302
    assert {"confirmed","reminder"} <= set(kinds(student))
    assert "registration" in kinds(org) and "registration" in kinds(admin)
    assert not notices(other)
    assert "confirmed" not in kinds(peer)
    reminder = next(n for n in notices(student) if n["kind"]=="reminder")
    assert "24 hours" in reminder["title"] and "Observatory" in reminder["message"]
    assert kinds(student).count("reminder")==1
    sync(c,peer,action="read",id=reminder["id"])
    assert next(n for n in notices(student) if n["id"]==reminder["id"])["unread"]
    before = sync(c,student)["unread"]
    assert sync(c,student,action="read",id=reminder["id"])["unread"]==before-1
    assert sync(c,student,action="all")["unread"]==0
    assert sync(c,student)["unread"]==0
    edit = f"/edit_event/{eid}"
    soon = now+timedelta(minutes=35)
    if soon.hour==23 and soon.minute>=55:
        soon -= timedelta(minutes=10)
    assert c.post(org,edit,**details(soon)).status_code==302
    assert "updated" in kinds(student) and "updated" in kinds(admin)
    assert [n["title"] for n in notices(student) if n["kind"]=="reminder"]==["Starts within an hour"]
    assert "updated" not in kinds(peer)
    assert c.post(admin,edit,**details(soon,organizer_id=3)).status_code==302
    assert not notices(org)
    assert "reminder" in kinds(other)
    assert c.post(admin,f"/participants/{eid}/4/remove").status_code==302
    assert "reminder" not in kinds(student)
    c.post(student,f"/register_event/{eid}")
    assert "reminder" in kinds(student)
    assert c.post(other,edit,**details(soon,status="cancelled")).status_code==302
    assert "cancelled" in kinds(student)
    assert "reminder" not in kinds(student) and "reminder" not in kinds(other)
    assert "cancelled" not in kinds(peer)
    assert c.post(c.app.test_client(),"/notifications").location == "/login"


def test_reminder_window_and_concurrent_polls(campus):
    c = campus
    user, other_tab = c.login(6), c.login(6)
    sync(c, user, action="all")
    now = c.scalar("SELECT NOW()")
    def schedule(minutes):
        start = now + timedelta(minutes=minutes)
        eid = c.event(title=f"Starts in {minutes}",date=str(start.date()),time=start.strftime("%H:%M"))
        c.sql("INSERT INTO participants(event_id,student_id) VALUES(%s,6)",(eid,))
        return eid
    far, tomorrow, soon = [schedule(m) for m in (1442,1439,59)]
    barrier = Barrier(2)
    def poll(client):
        barrier.wait(timeout=10)
        return sync(c,client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(poll, (user,other_tab)))
    for result in results:
        assert result["unread"] == 2
        assert {n["url"] for n in result["items"] if n["unread"]} == {f"/event_details/{tomorrow}",f"/event_details/{soon}"}
    assert c.scalar("SELECT COUNT(*) FROM notifications WHERE user_id=6 AND event_id=%s",(far,))==0
