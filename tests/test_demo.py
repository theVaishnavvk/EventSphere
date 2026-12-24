from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from bs4 import BeautifulSoup


def test_demo_calendar(campus):
    c = campus
    runner = c.app.test_cli_runner()
    command = ["seed-demo-events"]
    # Multiple active organizers must be disambiguated before anything is written.
    result = runner.invoke(args=command)
    assert result.exit_code == 1 and "--organizer" in result.output
    assert c.scalar("SELECT COUNT(*) FROM events") == 0
    command += ["--organizer", "organizer@example.edu"]
    result = runner.invoke(args=command)
    assert result.exit_code == 0 and "Added 6" in result.output
    events = c.sql("""SELECT * FROM events WHERE status='upcoming' AND event_date>CURDATE()
                      ORDER BY event_date""")
    assert len(events) == len({e["event_date"] for e in events}) == 6
    assert [(e["created_by"], e["organizer_id"]) for e in events] == [(2, 2), (1, None)] * 3

    admin, organizer, other, student = [c.login(uid) for uid in (1, 2, 3, 4)]
    for client, count in [(admin, 6), (organizer, 3), (other, 0), (student, 0), (c.app.test_client(), 0)]:
        calendar = BeautifulSoup(client.get("/").data, "html.parser")
        assert len(calendar.select('[aria-label="Events"] article')) == 6
        assert len(calendar.select('a[href="/add_event"]')) == int(client in (admin, organizer, other))
        for action in ("edit_event", "participants"):
            assert len(calendar.select(f'a[href^="/{action}/"]')) == count
        assert len(calendar.select('a[href^="/register_event/"]')) == (6 if client == student else 0)

    assert b"No events found" not in student.get("/my_events").data
    for event in events[:2]:
        eid = event["event_id"]
        assert c.post(student, f"/register_event/{eid}").status_code == 302
        assert b"student@example.edu" in admin.get(f"/participants/{eid}").data
        assert organizer.get(f"/participants/{eid}").status_code == (200 if event["organizer_id"] else 403)

    result = runner.invoke(args=command)
    assert result.exit_code == 0 and "Added 0" in result.output
    assert c.sql("SELECT * FROM events ORDER BY event_date") == events
    assert c.scalar("SELECT COUNT(*) FROM participants") == 2

    full = events[2]["event_id"]
    c.sql("UPDATE events SET max_participants=1 WHERE event_id=%s", (full,))
    c.sql("INSERT INTO participants(event_id, student_id) VALUES(%s, 5)", (full,))
    page = BeautifulSoup(student.get("/my_events").data, "html.parser")
    assert len(page.select('[aria-label="Your registrations"] article')) == 2
    assert [a.text for a in page.select(".suggestions article h2 a")] == [e["title"] for e in events[3:]]
    assert b"Open for registration" not in student.get("/my_events?status=completed").data


def test_public_examples(campus):
    c = campus
    guest = c.app.test_client()
    page = BeautifulSoup(guest.get("/").data, "html.parser")
    assert page.select_one(".brand").get_text(strip=True) == "EventSphere"
    assert page.title.text.startswith("EventSphere")
    examples = page.select('[aria-label="Sample events"] article')
    assert {e.select_one(".tag").text for e in examples} == {"Upcoming", "Ongoing", "Completed", "Cancelled"}
    assert all("confirmed" in e.text for e in examples)
    dates = [e.time["datetime"] for e in examples]
    assert dates == sorted(dates)
    for item in examples:
        detail = guest.get(item.h2.a["href"])
        assert detail.status_code == 200 and b"Sample event" in detail.data
        assert b"/register_event/" not in detail.data
    assert guest.get("/sample_events/unknown").status_code == 404
    for status in ("upcoming", "ongoing", "completed", "cancelled"):
        results = BeautifulSoup(guest.get("/?status=" + status).data, "html.parser")
        assert {tag.text.lower() for tag in results.select("article .tag")} == {status}
    auditions = guest.get("/?q=black+box").data
    assert b"21 confirmed" in auditions and b"15 applicants awaiting review" in auditions
    assert b"Sample events" not in guest.get("/?q=nonexistent-room").data
    assert b"Sample events" not in c.login().get("/admin_dashboard").data


def test_sample_registration(campus):
    c = campus
    student, peer, admin = c.login(5), c.login(6), c.login()
    for slug in ("quiz-finals", "lake-walk"):
        url = f"/sample_events/{slug}"
        assert b">Register</a>" not in student.get(url).data
        assert c.post(student, url + "/register").status_code == 404

    before = c.scalar("SELECT COUNT(*) FROM events")
    page = BeautifulSoup(student.get("/").data, "html.parser")
    cards = page.select('[aria-label="Sample events"] article')
    open_cards = [card for card in cards if card.select_one(".upcoming,.ongoing")]
    assert len(open_cards) == 3
    for card in open_cards:
        path = card.select_one(".side a.button")["href"]
        assert path.endswith("/register")
        assert path.encode() in student.get(card.h2.a["href"]).data
        assert admin.get(path).status_code == 403
        assert b"Confirm registration" in student.get(path).data
    assert c.scalar("SELECT COUNT(*) FROM events") == before

    path = "/sample_events/theatre-auditions/register"
    date = BeautifulSoup(student.get(path).data, "html.parser").select_one("input[name=date]")["value"]
    assert c.post(student, path, date=c.past).status_code == 409
    barrier = Barrier(2)

    def book(client):
        barrier.wait(timeout=10)
        return c.post(client, path, date=date)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, [student, peer]))
    assert results[0].location == results[1].location
    assert c.scalar("SELECT COUNT(*) FROM events") == before + 1
    assert b"9 seats remaining" in student.get(results[0].location).data
    assert b"23 confirmed" in student.get(results[0].location).data
    assert b"Already registered" in peer.get("/sample_events/theatre-auditions").data
    assert b"Annual Theatre Fest Auditions" in student.get("/my_events").data
    listings = BeautifulSoup(student.get("/").data, "html.parser").select("article h2 a")
    assert [a.text for a in listings].count("Annual Theatre Fest Auditions") == 1
    c.post(student, path, date=date)
    assert c.scalar("""SELECT COUNT(*) FROM participants JOIN events USING(event_id)
                       WHERE title='Annual Theatre Fest Auditions'""") == 2


def test_ongoing_last_seat(campus):
    c = campus
    student, peer = c.login(4), c.login(5)
    eid = c.event(title="Open now", status="ongoing", date=str(c.scalar("SELECT CURDATE()")),
                  time="00:00", max_participants=1)
    path = f"/register_event/{eid}"
    for url in ("/?status=ongoing", "/my_events", f"/event_details/{eid}"):
        assert path.encode() in student.get(url).data
    assert b"Confirm registration" in peer.get(path).data
    assert c.post(student, path).status_code == 302
    assert c.post(peer, path).status_code == 302
    assert b"Event full" in peer.get(f"/event_details/{eid}").data
    assert path.encode() not in peer.get("/?status=ongoing").data
    assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s", (eid,)) == 1
