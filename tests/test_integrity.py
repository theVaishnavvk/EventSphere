import csv
import io

import pytest
from mysql.connector import Error, IntegrityError

from db import transaction


def download(client, path):
    response = client.get(path)
    assert response.status_code == 200 and response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"].startswith("attachment;")
    return list(csv.reader(io.StringIO(response.data.decode("utf-8-sig"))))


def test_attendance_and_exports(campus):
    c = campus
    a, o, other, student = (c.login(i) for i in (1,2,3,4))
    eid = c.event()
    path = f"/participants/{eid}"
    export = f"/export_participants/{eid}"
    assert len(download(a, export)) == 1
    assert b"No registrations" in o.get(path).data
    names = ['Jaya, "नमस्ते"', '=SUM(A1:A2)', '+42', '-42', '@test']
    for ix, name in enumerate(names):
        uid = c.sql("""INSERT INTO users(name,email,password_hash,role)
                       SELECT %s,%s,password_hash,role FROM users WHERE user_id=4""",
                    (name,f"test{ix}@example.edu"))
        c.sql("INSERT INTO participants(event_id,student_id) VALUES(%s,%s)",(eid,uid))
    extra = c.event(title="Different event")
    c.sql("INSERT INTO participants(event_id,student_id) VALUES(%s,6)",(extra,))
    assert c.post(student,f"/register_event/{eid}").status_code == 302
    report = download(o, export)
    assert len(report)==7 and all(len(r)==8 for r in report)
    assert set(r[0] for r in report[1:])=={names[0],"Student",*("'"+n for n in names[1:])}
    stamp=c.scalar("SELECT registered_at FROM participants WHERE student_id=4 AND event_id=%s",(eid,))
    assert stamp.strftime("%d %b %Y, %H:%M").encode() in o.get(path).data
    assert b"<dd>6</dd>" in a.get(path).data
    mark=f"/mark_attendance/{eid}/4/"
    assert o.get(mark+"1").status_code==405
    assert c.post(o,mark+"9").status_code==400
    assert c.post(o,f"/mark_attendance/{eid}/6/1").status_code==404
    assert c.post(other,mark+"1").status_code==403
    for state,label,expected,client in [("clear","Not marked",None,a),("1","Present",1,o),("0","Absent",0,a),("clear","Not marked",None,o)]:
        assert c.post(client,mark+state).status_code==302
        assert c.scalar("SELECT attendance FROM participants WHERE student_id=4 AND event_id=%s",(eid,))==expected
        assert [r for r in download(a,export) if r[0]=="Student"]==[["Student","","","","","student@example.edu",str(stamp),label]]
        assert f"<td>{label}</td>".encode() in client.get(path).data
    for kind in ("events","students"):
        data=download(a,"/reports/"+kind)
        assert len(data)==(3 if kind=="events" else 9)
        assert o.get("/reports/"+kind).status_code==403
    assert a.get("/reports/absent").status_code==404
    assert download(a,"/reports/events")[1][-2:]==["6","0"]
    remove=path+"/4/remove"
    assert c.post(o,remove).status_code==403
    assert c.post(a,remove).status_code==302
    assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==5
    assert c.post(a,remove).status_code==404
    assert c.post(a,f"/delete_event/{eid}").status_code==302
    assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==0
    assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(extra,))==1
    assert a.get(path).status_code==404


def test_constraints_and_rollback(campus):
    c=campus
    eid=c.event()
    c.sql("INSERT INTO participants(event_id,student_id) VALUES(%s,4)",(eid,))
    for query,params in [
        ("INSERT INTO participants(event_id,student_id) VALUES(%s,4)",(eid,)),
        ("INSERT INTO participants(event_id,student_id) VALUES(%s,99999)",(eid,)),
        ("INSERT INTO participants(event_id,student_id) VALUES(99999,4)",()),
        ("INSERT INTO users(name,email,role,password_hash) SELECT name,UPPER(email),role,password_hash FROM users WHERE user_id=1",()),
        ("UPDATE events SET max_participants=0 WHERE event_id=%s",(eid,)),
        ("UPDATE participants SET attendance=9 WHERE event_id=%s",(eid,))]:
        with pytest.raises(Error) as failure:
            c.sql(query,params)
        assert failure.value.errno in (1062, 1452, 3819)
    with pytest.raises(IntegrityError):
        with transaction(c.db) as cur:
            cur.execute("UPDATE events SET title='Temporary' WHERE event_id=%s",(eid,))
            cur.execute("INSERT INTO participants(event_id,student_id) VALUES(%s,4)",(eid,))
    assert c.scalar("SELECT title FROM events WHERE event_id=%s",(eid,))=="Campus concert"
    a=c.login()
    for state in (0,1):
        c.post(a,f"/users/4/{state}")
        assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s",(eid,))==1


def test_protection_and_input(campus,monkeypatch):
    c=campus
    guest=c.app.test_client()
    assert guest.get("/event_details/9999999999999").status_code==404
    for path in ("/users","/users/new","/admin_dashboard","/organizer_dashboard","/my_events",
                 "/participants/1","/export_participants/1","/reports/events","/add_event","/edit_event/1","/register_event/1"):
        assert guest.get(path).location=="/login"
    for rule in c.app.url_map.iter_rules():
        if "POST" in rule.methods:
            path=c.app.url_map.bind("localhost").build(rule.endpoint, {key:1 for key in rule.arguments},method="POST")
            for data in ({},{"csrf_token":"wrong"},{"csrf_token":"नमस्ते"}):
                assert guest.post(path,data=data).status_code==400
            if "GET" not in rule.methods:
                assert guest.get(path).status_code==405
    a=c.login()
    s=c.login(4)
    for path in ("/add_event","/users/new","/admin_dashboard","/organizer_dashboard"):
        assert s.get(path).status_code==403
    assert c.post(s,"/add_event",**c.form()).status_code==403
    assert c.post(a,"/register_event/1").status_code==403
    assert c.post(c.login(2),"/register_event/1").status_code==403
    title="<script>alert('x')</script>"
    assert c.post(a,"/add_event",**c.form(title=title,location="O'Brien")).status_code==302
    eid=c.scalar("SELECT event_id FROM events WHERE title=%s",(title,))
    data=guest.get(f"/event_details/{eid}").data
    assert b"&lt;script&gt;" in data and title.encode() not in data
    assert b"No events found" in guest.get("/",query_string={"q":"' OR 1=1 --"}).data
    assert "frame-ancestors 'none'" in guest.get("/").headers["Content-Security-Policy"]
    def unavailable(*args,**kwargs):
        raise Error("sensitive connection data")
    monkeypatch.setattr("db.mysql.connector.connect", unavailable)
    response=guest.get("/")
    assert response.status_code==503 and b"sensitive" not in response.data and b"Traceback" not in response.data
