"""Public account routes with isolated users and no database connection."""
from contextlib import nullcontext
from secrets import token_hex
from threading import Thread
from types import SimpleNamespace

import pytest
from mysql.connector import IntegrityError
from playwright.sync_api import expect, sync_playwright
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

import accounts
from app import create_app


@pytest.fixture
def auth_app(monkeypatch):
    app = create_app(dict(TESTING=True, SECRET_KEY=token_hex(32), DB={}))
    users = {}
    monkeypatch.setattr(accounts, "transaction", lambda db: nullcontext())

    def insert(sql, args):
        name, email, password_hash, role = args
        if email in users:
            raise IntegrityError(errno=1062)
        uid = len(users) + 1
        users[email] = dict(user_id=uid, name=name, email=email, role=role,
                            password_hash=password_hash, session_version=1)
        return SimpleNamespace(lastrowid=uid)

    monkeypatch.setattr(accounts, "execute", insert)
    monkeypatch.setattr(accounts, "one", lambda sql, args: users.get(args[0]))
    for role in accounts.DASH:
        insert("", (role, role + "@example.edu", generate_password_hash("campus-test"), role))
    return app


def test_auth_routes(auth_app):
    for uid, role in enumerate(accounts.DASH, 1):
        client = auth_app.test_client()
        client.get("/login")
        with client.session_transaction() as session:
            data = dict(email=role + "@example.edu", role=role, password="campus-test",
                        csrf_token=session["_csrf"])
        assert client.post("/login", data=dict(data, csrf_token="")).status_code == 400
        assert b"Check your email" in client.post("/login", data=dict(data, password="bad")).data
        response = client.post("/login", data=data)
        assert response.status_code == 302
        assert response.location == ("/" if role == "student" else "/" + accounts.DASH[role])
        with client.session_transaction() as session:
            assert session["user_id"] == uid and session["version"] == 1

    client = auth_app.test_client()
    client.get("/register")
    with client.session_transaction() as session:
        data = dict(email="new@example.edu", name="Test Student", password="campus-test",
                    confirm_password="campus-test", csrf_token=session["_csrf"])
    assert client.post("/register", data=dict(data, role="admin")).status_code == 403
    mismatch = client.post("/register", data=dict(data, confirm_password="wrong"))
    assert b"Passwords do not match" in mismatch.data
    assert client.post("/register", data=data).location == "/login"
    assert b"already in use" in client.post("/register", data=data).data
    data["role"] = "student"
    assert client.post("/login", data=data).location == "/"


@pytest.fixture
def auth_server(auth_app):
    server = make_server("127.0.0.1", 0, auth_app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize("width,motion", [
    (1366, "no-preference"), (390, "no-preference"), (320, "reduce"), (1024, "reduce"),
])
def test_auth_browser(auth_server, width, motion):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": width, "height": 800}, reduced_motion=motion)
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script("""
            addEventListener("pagereveal", event => {
              if (!event.viewTransition) return;
              event.viewTransition.ready.then(() => {
                const root = document.documentElement;
                const effects = document.getAnimations();
                const endTime = selector => document.querySelector(selector).getAnimations()
                  .reduce((end, a) => Math.max(end, a.effect.getComputedTiming().endTime), 0);
                const layer = name => getComputedStyle(root, "::view-transition-" + name);
                root.dataset.motion = JSON.stringify({
                  effects: effects.map(a => a.animationName),
                  curtainEnd: endTime(".auth-curtain"),
                  actionsEnd: endTime(".auth-actions"),
                  oldGreeting: layer("old(auth-welcome)").animationName,
                  newArtwork: layer("new(auth-visual)").animationName,
                  newCard: layer("new(auth-card)").animationName,
                  oldForm: layer("old(auth-form)").animationName,
                  newForm: layer("new(auth-form)").animationName
                });
              }, () => {});
            });
        """)
        page.goto(auth_server + "/login")
        for path in ("/login", "/register", "/login"):
            if not page.url.endswith(path):
                page.locator(".auth-actions a").click()
                if motion != "reduce" and page.evaluate("'onpagereveal' in window"):
                    transition = page.locator("html[data-motion]").evaluate("el => JSON.parse(el.dataset.motion)")
                    assert transition["oldGreeting"] == "auth-fade"
                    assert transition["newArtwork"] == transition["newCard"] == "none"
                    if width > 820:
                        assert "auth-sweep" in transition["effects"]
                        assert 0 < transition["actionsEnd"] <= transition["curtainEnd"] == 600
                    else:
                        assert "auth-sweep" not in transition["effects"]
                        assert transition["oldForm"] == transition["newForm"] == "auth-fade"
                    expect(page.locator("html:active-view-transition")).to_have_count(0)
            expect(page).to_have_url(auth_server + path)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("form").count() == 1
            form = page.locator(".auth-form").bounding_box()
            if width > 820:
                assert (form["x"] < width / 2) == (path == "/login")
            if motion == "reduce":
                assert page.evaluate("document.getAnimations().length") == 0

        page.locator("#email").fill("admin@example.edu")
        page.locator("#role").select_option("admin")
        page.locator("#password").fill("wrong")
        page.keyboard.press("Tab")
        toggle = page.get_by_role("button", name="Show password")
        expect(toggle).to_be_focused()
        assert toggle.evaluate("el => getComputedStyle(el).outlineStyle === 'solid'")
        page.keyboard.press("Space")
        expect(page.locator("#password")).to_have_attribute("type", "text")
        page.evaluate("""document.addEventListener("submit", () => {
            const button = document.querySelector(".auth-submit");
            sessionStorage.setItem("busy", button.getAttribute("aria-disabled"));
        })""")
        page.locator(".auth-submit").click()
        expect(page.get_by_role("alert")).to_contain_text("Check your email")
        assert page.evaluate("sessionStorage.getItem('busy')") == "true"
        expect(page.locator("#role")).to_have_value("admin")
        page.locator(".auth-actions a").click()
        expect(page.locator("[name=role]")).to_have_count(0)
        page.locator("#name").fill("Test Student")
        page.locator("#email").fill("admin@example.edu")
        page.locator("#password").fill("campus-test")
        page.locator("#confirm_password").fill("campus-typo")
        page.locator(".auth-submit").click()
        expect(page.locator("#confirm_password-hint")).to_have_text("Passwords do not match.")
        expect(page.locator("#confirm_password")).to_be_focused()
        page.locator("#confirm_password").fill("campus-test")
        expect(page.locator("#confirm_password-hint")).to_have_text("Passwords match.")
        page.locator(".auth-submit").click()
        expect(page.get_by_role("alert")).to_contain_text("already in use")
        page.locator("#email").fill("new@example.edu")
        page.locator("#password").fill("campus-test")
        page.locator("#confirm_password").fill("campus-test")
        page.locator(".auth-submit").click()
        expect(page.get_by_role("alert")).to_contain_text("Account created")
        assert not errors
        browser.close()


def test_auth_without_javascript(auth_server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(java_script_enabled=False)
        page.goto(auth_server + "/login")
        expect(page.locator(".auth-reveal")).to_be_hidden()
        page.locator(".auth-actions a").click()
        page.locator("#name").fill("Test Student")
        page.locator("#email").fill("new@example.edu")
        page.locator("#password").fill("campus-test")
        page.locator("#confirm_password").fill("campus-test")
        page.locator(".auth-submit").click()
        expect(page.get_by_role("alert")).to_contain_text("Account created")
        browser.close()
