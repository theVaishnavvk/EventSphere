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
