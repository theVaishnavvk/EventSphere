from statistics import median
from time import perf_counter

from bs4 import BeautifulSoup

from db import transaction


def test_load(campus):
    c=campus
    with transaction(c.db) as cur:
        cur.executemany("""INSERT INTO events(title,description,event_date,event_time,location,
                           status,max_participants,organizer_id,created_by)
                           VALUES(%s,'Series',%s,'11:15','Hall','upcoming',50,2,2)""",
                        [(f"Talk {i}",c.future) for i in range(1000)])
        cur.execute("""INSERT INTO participants(event_id,student_id)
                       SELECT event_id,user_id FROM events CROSS JOIN users WHERE role='student'""")
    assert c.scalar("SELECT COUNT(*) FROM participants")==3000
    a=c.login()
    before=c.scalar("SELECT COUNT(*) FROM information_schema.processlist WHERE db=DATABASE()")
    times=[]
    for i in range(25):
        start=perf_counter()
        response=a.get("/admin_dashboard?page="+str(i+1))
        times.append((perf_counter()-start)*1000)
        assert response.status_code==200
        soup=BeautifulSoup(response.data,"html.parser")
        assert len(soup.select("article"))==12
        assert soup.select_one("h2").get_text()==f"Talk {i*12}"
        assert [n.get_text() for n in soup.select("dd")][:2]==["1000","3000"]
    assert c.scalar("SELECT COUNT(*) FROM information_schema.processlist WHERE db=DATABASE()")==before
    for query in ["SELECT * FROM events WHERE status='upcoming' AND event_date>=CURDATE() ORDER BY event_date,event_time LIMIT 12",
                  "SELECT * FROM events WHERE organizer_id=2 ORDER BY event_date,event_time LIMIT 12",
                  "SELECT COUNT(*) FROM participants WHERE event_id=1",
                  "SELECT event_id FROM participants WHERE student_id=4"]:
        plan=c.sql("EXPLAIN "+query)[0]
        print("EXPLAIN",plan["key"],plan["type"],plan["rows"])
        assert plan["key"]
    print(f"25 pages, median {median(times):.1f} ms, max {max(times):.1f} ms, connections {before} before and after")
    assert b"Talk 999" in a.get("/?page=84").data
    soup=BeautifulSoup(a.get("/?status=upcoming&_external=1&endpoint=bad").data,"html.parser")
    assert soup.select_one(".pager a")["href"]=="/?page=2&status=upcoming"
    assert b"Talk 999" in a.get("/?q=Talk+999&status=upcoming").data
    ongoing = a.get("/?status=ongoing").data
    assert b"Campus Hackathon" in ongoing and b"Talk " not in ongoing
