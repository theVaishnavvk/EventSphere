import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from werkzeug.security import check_password_hash

from app import create_app
from create_db import initialize, seed


def test_install_and_empty(campus):
    c = campus
    before = c.sql("SELECT * FROM users ORDER BY user_id")
    initialize(c.db)
    seed(c.db, c.accounts)
    assert len(before) == 6 and before == c.sql("SELECT * FROM users ORDER BY user_id")
    assert all(check_password_hash(r["password_hash"], c.password) for r in before)
    assert len(c.sql("SHOW TABLES")) == 8
    assert c.scalar("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND engine='InnoDB'") == 8
    guest = c.app.test_client()
    home = guest.get("/").data
    assert b"Sample events" in home and b"No events found" not in home
    assert c.scalar("SELECT COUNT(*) FROM events") == 0
    assert not c.app.debug
    for asset in ("css/style.css", "js/script.js", "campus.svg"):
        assert guest.get("/static/" + asset).status_code == 200
    assert len(list(c.app.url_map.iter_rules())) == 29


def test_auth(campus):
    c = campus
    guest = c.app.test_client()
    for values in ({}, dict(email="bad", role="student", password=c.password),
                   dict(email="student@example.edu", role="admin", password=c.password),
                   dict(email="student@example.edu", role="student", password="wrong")):
        assert b"Check your email" in c.post(guest, "/login", **values).data
        with guest.session_transaction() as session:
            assert "user_id" not in session
    valid = dict(name="Test Student", email="New@Example.edu ", password=c.password, confirm_password=c.password)
    for change in ({"name":" "}, {"email":"abc@"}, {"email":"a@foo..edu"}, {"password":"short"},
                   {"confirm_password":"wrong"}, {"email":"ADMIN@EXAMPLE.EDU"}):
        assert b'role="alert"' in c.post(guest, "/register", **dict(valid, **change)).data
    assert c.post(guest, "/register", **valid, role="admin").status_code == 403
    assert c.scalar("SELECT COUNT(*) FROM users") == 6
    assert c.post(guest, "/register", **valid).location == "/login"
    user = c.sql("SELECT * FROM users WHERE email='new@example.edu'")[0]
    assert user["role"] == "student" and check_password_hash(user["password_hash"], c.password)
    assert b"already in use" in c.post(guest, "/register", **valid).data
    new_password = secrets.token_urlsafe(16)
    result = c.app.test_cli_runner().invoke(args=["reset-password", user["email"]],
                                           input=f"{new_password}\n{new_password}\n")
    assert result.exit_code == 0
    assert check_password_hash(c.scalar("SELECT password_hash FROM users WHERE user_id=%s", (user["user_id"],)), new_password)


@pytest.mark.parametrize("uid,path", [(1,"/admin_dashboard"), (2,"/organizer_dashboard"), (4,"/my_events")])
def test_session_restart(campus, uid, path):
    c = campus
    client = c.login(uid)
    for _ in range(2):
        response = client.get(path)
        assert b"Sign out" in response.data and "no-store" in response.headers["Cache-Control"]
    restarted = create_app(c.options).test_client()
    restarted.set_cookie("session", client.get_cookie("session").value)
    assert restarted.get(path).status_code == 200
    assert client.get("/logout").status_code == 405
    assert c.post(client, "/logout").status_code == 302
    assert client.get(path).location == "/login"
    assert restarted.get(path).location == "/login"
    client.set_cookie("session", "invalid")
    assert client.get(path).location == "/login"
    assert restarted.get(path).location == "/login"


def test_manage(campus):
    c = campus
    admin, student = c.login(), c.login(4)
    for role in ("organizer", "student", "admin"):
        data = dict(name="New " + role, role=role, email="created"+role+"@example.edu",
                    password=c.password, confirm_password=c.password, department="Design")
        assert c.post(admin, "/users/new", **data).status_code == 302
        uid = c.scalar("SELECT user_id FROM users WHERE email=%s AND role=%s", (data["email"],role))
        if role == "organizer":
            assert c.scalar("SELECT department FROM organizer_profiles WHERE user_id=%s",(uid,)) == "Design"
        assert data["email"].encode() in admin.get("/users?role="+role).data
        assert student.get("/users").status_code == 403
        assert c.post(student, f"/users/{uid}/0").status_code == 403
    assert b"<dd>2</dd>" in admin.get("/admin_dashboard").data
    assert c.post(admin, "/users/1/0").status_code == 400
    for uid in (4,2):
        old = c.login(uid)
        assert c.post(admin, f"/users/{uid}/0").status_code == 302
        assert c.scalar("SELECT active FROM users WHERE user_id=%s",(uid,)) == 0
        assert old.get("/").data.count(b"Sign out") == 0
        role,_,email,password = c.accounts[uid-1]
        assert b"Check your email" in c.post(old,"/login",role=role,email=email,password=password).data
        assert c.post(admin, f"/users/{uid}/1").status_code == 302
        assert c.scalar("SELECT active FROM users WHERE user_id=%s",(uid,)) == 1
        c.login(uid)


def test_event_crud_and_scope(campus):
    c = campus
    a, o, other, student = (c.login(i) for i in (1,2,3,4))
    for change in ({"title":""}, {"location":" "}, {"date":"2026-02-31"}, {"date":c.past}, {"time":"25:00"},
                   {"max_participants":0}, {"max_participants":"3.5"}, {"status":"invalid"},
                   {"organizer_id":4},{"organizer_id":99999},{"organizer_id":"2abc"}):
        assert b'role="alert"' in c.post(a, "/add_event", **c.form(**change)).data
    assert c.scalar("SELECT COUNT(*) FROM events")==0
    assert c.post(o,"/add_event",**c.form(organizer_id=3)).status_code==403
    assert c.post(o, "/add_event", **c.form()).status_code==302
    event = c.sql("SELECT * FROM events")[0]
    eid = event["event_id"]
    assert event["created_by"]==event["organizer_id"]==2
    edit, details = f"/edit_event/{eid}", f"/event_details/{eid}"
    assert b'09:05' in o.get(edit).data
    assert b'09:05 AM' in student.get(details).data
    for client in (other, student):
        for path in [edit, f"/participants/{eid}",f"/export_participants/{eid}"]:
            assert client.get(path).status_code==403
        assert c.post(client,edit,**c.form()).status_code==403
        assert c.post(client,f"/delete_event/{eid}").status_code==403
        assert c.post(client,f"/mark_attendance/{eid}/4/1").status_code==403
    assert c.post(o,f"/delete_event/{eid}").status_code==403
    assert c.post(o,edit,**c.form(title="Revised")).status_code==302
    assert c.scalar("SELECT title FROM events WHERE event_id=%s",(eid,))=="Revised"
    assert c.post(a,edit,**c.form(organizer_id=3)).status_code==302
    assert c.scalar("SELECT organizer_id FROM events WHERE event_id=%s",(eid,))==3
    assert o.get(edit).status_code==403
    assert c.post(other,edit,**c.form(status="cancelled")).status_code==302
    assert c.scalar("SELECT status FROM events WHERE event_id=%s",(eid,))=="cancelled"
    assert c.post(a,"/add_event",**c.form(organizer_id=2,title="A"*150)).status_code==302
    assert b"A"*150 in student.get("/").data
    assert student.get("/event_details/999999").status_code==404


def test_registration_and_concurrency(campus):
    c = campus
    student=c.login(4)
    for values in (dict(status="cancelled"),dict(status="completed"),dict(date=c.past),
                   dict(status="ongoing", date=c.past),dict(status="ongoing"),dict(status="archived")):
        eid=c.event(title="Closed"+str(values), **values)
        for client_method in ("get","post"):
            path=f"/register_event/{eid}"
            response=student.get(path) if client_method=="get" else c.post(student,path)
            assert response.status_code==302
        assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==0
    assert b"Closed" not in student.get("/?status=upcoming").data
    assert c.post(student,"/register_event/99999").status_code==404
    for uids, capacity in [([4,5,6],1),([4,4,4],4)]:
        eid=c.event(max_participants=capacity,title="Race")
        path=f"/register_event/{eid}"
        assert b"Confirm registration" in student.get(path).data
        barrier=Barrier(len(uids))
        clients=[c.login(i) for i in uids]
        def submit(client):
            barrier.wait(timeout=10)
            return c.post(client,path)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(submit,clients))
        assert all(r.status_code==302 for r in results)
        assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==1
        assert c.post(student,path).status_code==302
        assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==1
        if capacity==1:
            assert b"0 seats remaining" in student.get(f"/event_details/{eid}").data
        else:
            assert b"Race" in student.get("/my_events").data
            assert b"Already registered" in student.get(f"/event_details/{eid}").data
            assert c.post(c.login(5),path).status_code==302
            assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==2
            assert b"capacity" in c.post(c.login(2),f"/edit_event/{eid}",**c.form(max_participants=1)).data
            assert c.scalar("SELECT max_participants FROM events WHERE event_id=%s",(eid,))==4
