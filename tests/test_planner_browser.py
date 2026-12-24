from datetime import timedelta
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def test_planner_browser(campus, tmp_path):
    c = campus
    day = c.scalar("SELECT CURDATE()") + timedelta(days=2)
    date = str(day)
    admin = c.login()
    for title, location in [("Campus debate", "Hall A"), ("Orchestra rehearsal", "Hall B")]:
        assert c.post(admin, "/add_event", **c.form(title=title, location=location, date=date)).status_code == 302
    eid = c.scalar("SELECT event_id FROM events WHERE title='Campus debate'")
    c.post(c.login(4), f"/register_event/{eid}")
    server = make_server("127.0.0.1", 0, c.app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            p = browser.new_page(viewport={"width": 1366, "height": 950})
            p.set_default_timeout(6000)
            errors, polls = [], []
            p.on("pageerror", lambda err: errors.append(str(err)))
            p.on("request", lambda req: polls.append(req.url) if req.url.endswith("/notifications") else None)
            url = f"http://127.0.0.1:{server.server_port}"

            def login(role):
                p.goto(url + "/login")
                p.locator("[name=email]").fill(role+"@example.edu")
                p.locator("[name=role]").select_option(role)
                p.locator("[name=password]").fill(c.password)
                p.locator(".stack button").click()
                expect(p.locator(".bell-open")).to_be_visible()

            login("student")
            expect(p.locator(".badge")).to_have_text("3")
            expect(p.locator(".next-event")).to_contain_text("Campus debate")
            expect(p.locator("[data-start]")).to_contain_text("Starts in")
            expect(p.locator("[aria-current=date]")).to_have_count(1)
            p.locator('[data-step="1"]').click()
            expect(p.locator("[aria-current=date]")).to_have_count(0)
            p.locator('[data-step="-1"]').click()
            expect(p.locator("[aria-current=date]")).to_have_count(1)
            p.locator(".today-link").click()
            expect(p.locator(".day-events")).to_contain_text("No events scheduled")
            if day.day < 3:
                p.locator('[data-step="1"]').click()
            marked = p.locator(f'button[data-date="{date}"]')
            expect(marked.locator(".day-dot")).to_have_text("2")
            expect(marked).to_have_class("mine")
            direction = "ArrowRight" if day.day == 1 else "ArrowLeft"
            marked.press(direction)
            expect(marked).not_to_be_focused()
            marked.press("Enter")
            expect(p.locator(".slot")).to_have_count(2)
            expect(p.locator(".slot .joined")).to_have_count(1)
            p.screenshot(path=str(tmp_path/"calendar.png"),full_page=True)
            p.locator(".bell-open").click()
            expect(p.locator(".notice-row.unread")).to_have_count(3)
            p.locator(".notice-actions button").first.click()
            expect(p.locator(".badge")).to_have_text("2")
            p.set_viewport_size({"width":390, "height":844})
            p.screenshot(path=str(tmp_path/"inbox.png"))
            p.locator(".inbox-head button").click()
            expect(p.locator(".badge")).to_be_hidden()
            p.keyboard.press("Escape")
            expect(p.locator("#inbox")).to_be_hidden()
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.locator(".slot a").first.click()
            expect(p.locator("main h1")).to_have_text("Campus debate")
            p.locator(".nav-toggle").click()
            p.get_by_role("button", name="Sign out").click()
            login("organizer")
            expect(p.locator(".month-card")).not_to_have_attribute("open", "")
            p.locator(".month-card summary").click()
            expect(p.locator(".month-days button").first).to_be_visible()
            p.get_by_role("link", name="+ Add event").click()
            p.locator("[name=date]").fill(date)
            expect(p.locator(".availability")).to_contain_text("2 other events")
            expect(p.locator(".availability button").first).to_be_visible()
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.screenshot(path=str(tmp_path/"availability.png"), full_page=True)
            p.locator(".availability button").first.click()
            expect(p.locator(".availability")).to_contain_text("No other events")
            assert p.locator("[name=date]").input_value() != date
            p.clock.install()
            p.evaluate("""() => {Object.defineProperty(document,'hidden',{value:true,configurable:true});
                                   document.dispatchEvent(new Event('visibilitychange'))}""")
            count = len(polls)
            p.clock.fast_forward(180000)
            assert len(polls) == count
            with p.expect_request("**/notifications"):
                p.evaluate("""() => {delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))}""")
            assert len(polls) == count+1
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
