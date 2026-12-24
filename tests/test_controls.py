import csv
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def test_controls(campus):
    c = campus
    eid = c.event(title="Workshop")
    for i in range(13):
        c.event(title=f"Other {i}")
    c.sql("INSERT INTO participants(event_id,student_id) VALUES(%s,4)", (eid,))
    server = make_server("127.0.0.1", 0, c.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 768, "height": 960})
            page.set_default_timeout(5000)
            page.goto(f"http://127.0.0.1:{server.server_port}/login")
            page.locator("[name=email]").fill("admin@example.edu")
            page.locator("[name=password]").fill(c.password)
            page.locator("[name=role]").select_option("admin")
            page.locator(".stack button").click()

            def follow(label):
                if label in {"Dashboard", "Accounts"}:
                    page.locator(".nav-toggle").click()
                page.get_by_role("link", name=label, exact=True).first.click()

            follow("Next")
            expect(page.locator("article")).to_have_count(2)
            follow("Previous")
            expect(page.locator("article")).to_have_count(12)
            for name in ("Event participation CSV", "Student activity CSV"):
                with page.expect_download() as export:
                    follow(name)
                with export.value.path().open(encoding="utf-8-sig", newline="") as f:
                    assert len(list(csv.reader(f))) == (15 if name.startswith("Event") else 4)
            for role in ("Students", "Organizers", "Admins"):
                follow(role)
                expect(page.locator("[name=role]")).to_have_value(role[:-1].lower())
                follow("Dashboard")
            follow("+ Add event")
            follow("Cancel")
            follow("Workshop")
            follow("Participants")
            for name, value in (("Absent", 0), ("Clear", None), ("Present", 1)):
                page.get_by_role("button", name=name+" for Student").click()
                expect(page.get_by_text("Attendance updated.", exact=True)).to_be_visible()
                assert c.scalar("SELECT attendance FROM participants") == value
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.get_by_text("Remove", exact=True).click()
            assert c.scalar("SELECT COUNT(*) FROM participants") == 1
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_text("Remove", exact=True).click()
            expect(page.get_by_text("Registration removed.", exact=True)).to_be_visible()
            assert c.scalar("SELECT COUNT(*) FROM participants") == 0
            follow("Dashboard")
            page.locator("select[name=status]").select_option("cancelled")
            page.locator("select[name=sort]").select_option("latest")
            page.locator(".filters button").click()
            expect(page.get_by_text("No events found")).to_be_visible()
            follow("Clear filters")
            expect(page.locator("article")).to_have_count(12)
            follow("Accounts")
            page.locator("input[name=q]").fill("Student")
            page.locator(".filters button").click()
            expect(page.locator("tbody tr")).to_have_count(1)
            follow("Reset")
            expect(page.locator("tbody tr")).to_have_count(6)
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
