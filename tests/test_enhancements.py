"""Regression tests for Campus Pulse, smart scheduling previews, alert scopes, and navbar UX."""
from datetime import timedelta
from threading import Thread

from bs4 import BeautifulSoup
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def test_campus_pulse_data_and_privacy(campus):
    c = campus
    admin, org, student = c.login(1), c.login(2), c.login(4)
    now = c.scalar("SELECT NOW()")
    today = now.date()
    # Real event today (if late at night, adjust time safely into future/ongoing)
    today_eid = c.event(title="Today Tech Meetup", date=str(today), time="00:00",
                        location="Auditorium", max_participants=4, status="ongoing")
    soon_eid = c.event(title="Limited Robotics Lab", date=str(today + timedelta(days=2)),
                       time="11:00", location="Lab 2", max_participants=2, status="upcoming")
    later_eid = c.event(title="Next Month Expo", date=str(today + timedelta(days=20)),
                        time="15:00", location="Main Hall", max_participants=50, status="upcoming")
    demo_eid = c.event(title="Fictional Showcase", date=str(today + timedelta(days=1)),
                       time="10:00", location="Demo Room", max_participants=3, status="upcoming")
    c.sql("INSERT INTO event_schedule(event_id, demo_key) VALUES(%s, 'seed-0')", (demo_eid,))

    assert c.post(student, f"/register_event/{today_eid}").status_code == 302
    assert c.post(student, f"/register_event/{soon_eid}").status_code == 302

    guest = c.app.test_client()
    soup = BeautifulSoup(guest.get("/").data, "html.parser")
    pulse = soup.select_one("section.pulse")
    assert pulse is not None
    text = pulse.get_text(" ", strip=True)
    assert "Campus Pulse" in text
    assert "Fictional Showcase" not in text
    assert "student@example.edu" not in text
    assert "Student" not in text or "Student registered" in text

    metrics = {card.select_one(".pulse-label").get_text(strip=True): card.select_one(".pulse-num").get_text(strip=True)
               for card in pulse.select(".pulse-card")}
    assert metrics["Upcoming events"] == "2"
    assert metrics["Happening today"] == "1"
    assert metrics["Next 7 days"] == "2"
    assert metrics["Total registrations"] == "2"

    assert "1 seat left" in text
    assert "Limited Robotics Lab" in text
    assert "Student registered" in text
    assert "Today Tech Meetup" in text
    assert later_eid and org and admin

    # Filtered views hide Campus Pulse to keep filtered results focused
    filtered = guest.get("/?status=ongoing").data
    assert b"section class=\"pulse\"" not in filtered


def test_calendar_staff_fields_and_organizer_update_alert(campus):
    c = campus
    admin, org, student = c.login(1), c.login(2), c.login(4)
    day = str(c.scalar("SELECT CURDATE()") + timedelta(days=5))
    assert c.post(admin, "/add_event", **c.form(
        title="Staff Sync Check", date=day, location="Board Room", organizer_id=2
    )).status_code == 302
    eid = c.scalar("SELECT event_id FROM events WHERE title='Staff Sync Check'")

    month_url = "/calendar?month=" + day[:7]
    guest_ev = c.app.test_client().get(month_url).get_json()["events"][0]
    student_ev = student.get(month_url).get_json()["events"][0]
    org_ev = org.get(month_url).get_json()["events"][0]
    admin_ev = admin.get(month_url).get_json()["events"][0]
    assert "organizer_id" not in guest_ev and "organizer_id" not in student_ev
    assert org_ev["organizer_id"] == 2 and org_ev["organizer_name"] == "Organizer"
    assert admin_ev["organizer_id"] == 2

    # Clear existing organizer notices, then update as admin without changing organizer
    assert c.post(org, "/notifications", action="all").status_code == 200
    assert c.post(admin, f"/edit_event/{eid}", **c.form(
        title="Staff Sync Check", date=day, location="Conference Hall", organizer_id=2
    )).status_code == 302
    items = c.post(org, "/notifications").get_json()["items"]
    assert any(n["kind"] == "updated" and n["unread"] and n["url"] == f"/event_details/{eid}" for n in items)


def test_navbar_pulse_and_conflict_preview_browser(campus):
    c = campus
    admin = c.login(1)
    day = str(c.scalar("SELECT CURDATE()") + timedelta(days=3))
    assert c.post(admin, "/add_event", **c.form(
        title="Morning Seminar", date=day, time="10:00", end_time="11:30", location="Seminar Hall", organizer_id=2
    )).status_code == 302

    server = make_server("127.0.0.1", 0, c.app, threaded=True)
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

            page.goto(url + "/")
            expect(page.locator(".nav-link.active")).to_have_text("Explore")
            expect(page.locator(".pulse")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.goto(url + "/login")
            page.locator("[name=email]").fill("admin@example.edu")
            page.locator("[name=role]").select_option("admin")
            page.locator("[name=password]").fill(c.password)
            page.locator(".stack button").click()
            expect(page.locator(".user-chip")).to_contain_text("Admin")

            page.get_by_role("link", name="+ Add event").click()
            page.locator("[name=date]").fill(day)
            page.locator("[name=time]").fill("10:30")
            page.locator("[name=end_time]").fill("11:00")
            page.locator("[name=location]").fill("  seminar hall ")
            expect(page.locator(".availability")).to_contain_text("Venue conflict")

            page.locator("[name=location]").fill("New Lab")
            expect(page.locator(".availability")).to_contain_text("is available for this time slot")

            page.locator("[name=organizer_id]").select_option("2")
            expect(page.locator(".availability")).to_contain_text("Organizer conflict")

            # Mobile viewport menu toggle & no overflow
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            toggle = page.locator(".nav-toggle")
            expect(toggle).to_be_visible()
            expect(toggle).to_have_attribute("aria-expanded", "true")
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "false")
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "true")
            page.keyboard.press("Escape")
            expect(toggle).to_have_attribute("aria-expanded", "false")
            page.emulate_media(reduced_motion="reduce")
            page.goto(url + "/")
            expect(toggle).to_have_attribute("aria-expanded", "false")
            expect(page.locator(".pulse-more")).not_to_have_attribute("open", "")
            page.locator(".pulse-more summary").press("Enter")
            expect(page.locator(".pulse-columns")).to_be_visible()
            assert page.locator(".pulse-num").first.evaluate("el => el.textContent === el.dataset.count")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
