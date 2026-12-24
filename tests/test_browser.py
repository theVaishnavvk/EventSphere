"""Run the complete workflow in two fresh databases, using installed Chrome."""
import csv
import threading

import pytest
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from conftest import Campus


def fill(page, **fields):
    for name, value in fields.items():
        control = page.locator(f'[name="{name}"]')
        if name in ("role", "status", "organizer_id", "academic_year"):
            control.select_option(str(value))
        else:
            control.fill(str(value))


def open_menu(page):
    toggle = page.locator(".nav-toggle")
    if toggle.is_visible() and toggle.get_attribute("aria-expanded") == "false":
        toggle.click()


def button(page, text):
    if text == "Sign out":
        open_menu(page)
    page.get_by_role("button", name=text, exact=True).click()


def link(page, text):
    if text in {"About", "Join as student", "Explore", "Sign in", "Profile", "My Events", "Dashboard", "Accounts"}:
        open_menu(page)
    page.get_by_role("link", name=text, exact=True).first.click()


@pytest.mark.parametrize("width", [1366, 390])
def test_browser(width, tmp_path):
    c = Campus()
    server = make_server("127.0.0.1", 0, c.app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            p = browser.new_page(viewport={"width":width,"height":900})
            p.set_default_timeout(5500)
            errors = []
            p.on("pageerror", lambda err: errors.append(str(err)))
            p.on("response", lambda res: errors.append(res.status) if res.status>=400 else None)
            p.on("dialog", lambda dialog: dialog.accept())

            def layout():
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert p.locator("input:not([type=hidden]),select,textarea").evaluate_all(
                    "fields => fields.every(f => f.labels.length > 0)")
                assert p.locator('a[href="#"],button:empty').count()==0
                assert p.locator("form[method=post]").evaluate_all(
                    """forms => forms.every(f => f.querySelector('[name="csrf_token"]'))""")

            def login(role):
                link(p, "Sign in")
                fill(p, email=role+"@example.edu" if role!="student" else "browser@example.edu",
                     password=c.password, role=role)
                button(p, "Sign in")
                open_menu(p)
                expect(p.get_by_role("button", name="Sign out")).to_be_visible()
                layout()

            def logout():
                button(p, "Sign out")
                expect(p.get_by_text("Signed out.", exact=True)).to_be_visible()

            p.goto(url)
            layout()
            p.keyboard.press("Tab")
            assert p.evaluate("document.activeElement.className")=="skip"
            assert p.evaluate("getComputedStyle(document.activeElement).outlineStyle")=="solid"
            p.keyboard.press("Enter")
            assert p.url.endswith("#content")
            link(p, "About")
            expect(p.get_by_role("heading", name="About Us", exact=True)).to_be_visible()
            expect(p.locator("main strong")).to_have_text(
                ["College Event Management System", "Discover. Participate. Connect."])
            layout()
            link(p, "Join as student")
            layout()
            fill(p,name='Browser, "Student"',email="browser@example.edu",password=c.password,
                 confirm_password=c.password)
            button(p,"Create account")
            expect(p.get_by_text("Account created.", exact=False)).to_be_visible()
            student=c.scalar("SELECT user_id FROM users WHERE email='browser@example.edu'")
            login("organizer")
            link(p,"Explore")
            layout()
            link(p,"+ Add event")
            layout()
            fill(p, **c.form())
            button(p,"Create event")
            expect(p.get_by_text("Event created.",exact=True)).to_be_visible()
            eid=c.scalar("SELECT event_id FROM events WHERE organizer_id=2 AND created_by=2")
            logout()
            login("admin")
            link(p,"Campus concert")
            expect(p.get_by_text("Organizer",exact=True).last).to_be_visible()
            link(p,"Edit event")
            fill(p,location="New Hall",organizer_id=2)
            button(p,"Save changes")
            expect(p.get_by_text("Event updated.",exact=True)).to_be_visible()
            assert c.scalar("SELECT location FROM events")=="New Hall"
            logout()
            login("student")
            link(p,"Profile")
            layout()
            fill(p,stream="Economics",academic_year="3",roll_number="E-002",phone="2025550142")
            Image.new("RGB", (600,400), "green").save(tmp_path/"portrait.png")
            p.locator('[name=photo]').set_input_files(tmp_path/"portrait.png")
            button(p,"Save changes")
            expect(p.get_by_text("Profile saved.")).to_be_visible()
            expect(p.locator("img.portrait")).to_be_visible()
            layout()
            p.screenshot(path=str(tmp_path/"profile.png"), full_page=True)
            link(p,"Explore")
            fill(p,q="New Hall")
            button(p,"Apply")
            expect(p.locator(".results").get_by_text("Campus concert")).to_be_visible()
            layout()
            p.set_viewport_size({"width":768,"height":950})
            layout()
            assert abs(p.locator(".filters button").bounding_box()["y"] - p.locator(".filters a").bounding_box()["y"]) < 10
            p.screenshot(path=str(tmp_path/"tablet.png"))
            p.set_viewport_size({"width":width,"height":900})
            p.screenshot(path=str(tmp_path/"home.png"))
            link(p,"Register")
            layout()
            button(p,"Confirm registration")
            expect(p.get_by_text("Registration confirmed.",exact=True)).to_be_visible()
            assert c.scalar("SELECT COUNT(*) FROM participants WHERE event_id=%s AND student_id=%s",(eid,student))==1
            link(p,"My Events")
            p.reload()
            expect(p.locator(".results").get_by_text("Campus concert")).to_be_visible()
            logout()
            p.go_back()
            if p.get_by_text("Campus concert").count():
                assert p.get_by_role("button",name="Sign out").count()==0
            p.goto(url+"/my_events")
            expect(p).to_have_url(url+"/login")
            login("organizer")
            link(p,"Participants")
            layout()
            link(p,'Browser, "Student"')
            expect(p.get_by_text("Economics")).to_be_visible()
            expect(p.get_by_text("2025550142")).to_be_visible()
            layout()
            p.go_back()
            if width<600:
                assert p.locator(".scroll").evaluate("d => { d.scrollLeft=200; return d.scrollLeft>0 }")
            p.get_by_role("button",name="Present for").click()
            expect(p.get_by_text("Attendance updated.",exact=True)).to_be_visible()
            assert c.scalar("SELECT attendance FROM participants")==1
            logout()
            login("admin")
            link(p,"Participants")
            with p.expect_download() as pending:
                link(p,"Export CSV")
            with pending.value.path().open(encoding="utf-8-sig",newline="") as f:
                report=list(csv.reader(f))
            assert len(report)==2 and report[1][-1]=="Present"
            assert report[1][:6]==['Browser, "Student"',"Economics","3","E-002","2025550142","browser@example.edu"]
            link(p,"Dashboard")
            link(p,"Edit event")
            fill(p,status="cancelled")
            button(p,"Save changes")
            expect(p.get_by_text("Event updated.",exact=True)).to_be_visible()
            assert c.scalar("SELECT status FROM events")=="cancelled"
            link(p,"Campus concert")
            button(p,"Delete event")
            expect(p.get_by_text("Event and registrations deleted.",exact=True)).to_be_visible()
            for table in ["events","participants"]:
                assert c.scalar("SELECT COUNT(*) FROM "+table)==0
            link(p,"Accounts")
            layout()
            link(p,"Create account")
            fill(p,role="organizer",name="New staff",email="staff@example.edu",
                 password=c.password,confirm_password=c.password,department="Design")
            button(p,"Create account")
            expect(p.get_by_text("staff@example.edu")).to_be_visible()
            row=p.get_by_role("row").filter(has_text="staff@example.edu")
            row.get_by_text("Deactivate").click()
            expect(row.get_by_text("Inactive")).to_be_visible()
            assert c.scalar("SELECT active FROM users WHERE email='staff@example.edu'")==0
            row.get_by_text("Activate",exact=True).click()
            expect(row.get_by_text("Active",exact=True)).to_be_visible()
            assert c.scalar("SELECT active FROM users WHERE email='staff@example.edu'")==1
            link(p,"Explore")
            link(p,"+ Add event")
            fill(p, **c.form(title="Admin workshop"))
            button(p,"Create event")
            expect(p.get_by_text("Event created.",exact=True)).to_be_visible()
            link(p,"Explore")
            link(p,"Edit event")
            fill(p,location="Lecture Hall")
            button(p,"Save changes")
            logout()
            login("student")
            link(p,"My Events")
            layout()
            expect(p.locator(".suggestions")).to_contain_text("Lecture Hall")
            link(p,"Register")
            button(p,"Confirm registration")
            link(p,"My Events")
            expect(p.get_by_text("Already registered")).to_be_visible()
            expect(p.locator(".suggestions")).to_have_count(0)
            assert c.scalar("SELECT COUNT(*) FROM participants JOIN events USING(event_id) WHERE created_by=1")==1
            link(p,"Profile")
            p.get_by_label("Remove photo when I save").check()
            button(p,"Save changes")
            expect(p.locator("img.portrait")).to_have_count(0)
            logout()
            link(p,"24-Hour Campus Hackathon")
            link(p,"Sign in to register")
            fill(p,email="browser@example.edu",password=c.password,role="student")
            button(p,"Sign in")
            expect(p.get_by_role("heading",name="24-Hour Campus Hackathon")).to_be_visible()
            button(p,"Confirm registration")
            expect(p.get_by_text("Registration confirmed.",exact=True)).to_be_visible()
            expect(p.get_by_text("7 seats remaining")).to_be_visible()
            link(p,"Explore")
            layout()
            expect(p.locator(".results").get_by_text("24-Hour Campus Hackathon")).to_have_count(1)
            p.locator("article").filter(has_text="Block Printing Workshop").get_by_role("link",name="Register").click()
            button(p,"Confirm registration")
            link(p,"My Events")
            for title in ("24-Hour Campus Hackathon","Block Printing Workshop"):
                expect(p.locator(".results").get_by_text(title)).to_be_visible()
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
