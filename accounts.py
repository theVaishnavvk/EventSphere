import re
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute, one, rows, transaction

site = Blueprint("site", __name__)
DASH = {"student": "my_events", "admin": "admin_dashboard", "organizer": "organizer_dashboard"}
PAGE_SIZE = 12


def valid_email(value):
    return (len(value) <= 254 and ".." not in value and
            re.fullmatch(r"[a-z0-9_+%-][a-z0-9_.+%-]{0,63}(?<!\.)@"
                         r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", value))


def access(*roles):
    """One transaction per dynamic request, including authentication and scope checks."""
    def decorate(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            with transaction(current_app.config["DB"]) as g.cursor:
                g.user = None
                if "user_id" in session:
                    g.user = one("""SELECT user_id,name,email,role FROM users WHERE user_id=%s
                                    AND active=1 AND session_version=%s""",
                                 (session["user_id"], session.get("version")))
                    if not g.user:
                        session.clear()
                if roles and not g.user:
                    flash("Sign in to continue.", "info")
                    return redirect(url_for(".login"))
                if roles and g.user["role"] not in roles:
                    abort(403)
                return view(*args, **kwargs)
        return wrapper
    return decorate


def page_args():
    page = max(1, min(request.args.get("page", 1, type=int), 100000))
    g.page = page
    g.query = request.args.get("q", "").strip()[:150]
    return PAGE_SIZE + 1, (page - 1) * PAGE_SIZE


def paged(result):
    g.more = len(result) > PAGE_SIZE
    return result[:PAGE_SIZE]


def dashboard():
    return redirect(url_for("." + DASH[g.user["role"]]))


@site.get("/about")
@access()
def about():
    return render_template("about.html")


@site.route("/login", methods=["GET", "POST"])
@access()
def login():
    if g.user:
        return dashboard()
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = one("SELECT * FROM users WHERE active=1 AND email=%s", (email,)) if valid_email(email) else None
        if (user and user["role"] == request.form.get("role") and 0 < len(password) <= 128
                and check_password_hash(user["password_hash"], password)):
            session.clear()
            session.update(user_id=user["user_id"], version=user["session_version"])
            if user["role"] == "student":
                event_id = request.args.get("event_id", type=int)
                if event_id and 0 < event_id <= 2147483647:
                    return redirect(url_for(".register_event", event_id=event_id))
                slug = request.args.get("slug", "")
                if re.fullmatch("[a-z-]{1,60}", slug):
                    return redirect(url_for(".register_event", slug=slug))
            return redirect(url_for(".home" if user["role"] == "student" else "." + DASH[user["role"]]))
        flash("Check your email, password and role, or contact an administrator.", "error")
    return render_template("account.html", mode="login")


@site.post("/logout")
@access()
def logout():
    if g.user:
        execute("UPDATE users SET session_version=session_version+1 WHERE user_id=%s", (g.user["user_id"],))
    session.clear()
    flash("Signed out.", "info")
    return redirect(url_for(".home"))


def create_account(managed):
    data = request.form
    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "student")
    department = data.get("department", "").strip()
    if role not in DASH or (not managed and role != "student"):
        abort(403)
    if not 1 <= len(name) <= 100 or not name.isprintable() or not valid_email(email):
        return "Enter a name of up to 100 characters and a valid email."
    if len(department) > 100:
        return "Department must be at most 100 characters."
    if len(password.strip()) < 10 or len(password) > 128:
        return "Use a password of 10 to 128 characters."
    if password != data.get("confirm_password"):
        return "Passwords do not match."
    try:
        uid = execute("INSERT INTO users(name,email,password_hash,role) VALUES(%s,%s,%s,%s)",
                      (name, email, generate_password_hash(password), role)).lastrowid
    except IntegrityError as exc:
        if exc.errno != 1062:
            raise
        return "That email is already in use."
    if role == "organizer" and department:
        execute("INSERT INTO organizer_profiles VALUES(%s,%s)", (uid, department))


@site.route("/register", methods=["GET", "POST"])
@access()
def register():
    if g.user:
        return dashboard()
    if request.method == "POST":
        error = create_account(False)
        if not error:
            flash("Account created. Sign in as a student.", "success")
            return redirect(url_for(".login"))
        flash(error, "error")
    return render_template("account.html", mode="register")


@site.route("/users/new", methods=["GET", "POST"])
@access("admin")
def new_user():
    if request.method == "POST":
        error = create_account(True)
        if not error:
            flash("Account created.", "success")
            return redirect(url_for(".users", role=request.form.get("role", "student")))
        flash(error, "error")
    return render_template("account.html", mode="new")


@site.get("/users")
@access("admin")
def users():
    limit, offset = page_args()
    role = request.args.get("role", "")
    if role and role not in DASH:
        abort(400)
    result = rows("""SELECT u.user_id,u.name,u.role,u.email,u.active,p.department
                     FROM users u LEFT JOIN organizer_profiles p USING(user_id)
                     WHERE (%s='' OR u.role=%s) AND (LOCATE(LOWER(%s) COLLATE utf8mb4_bin,LOWER(u.name) COLLATE utf8mb4_bin)
                     OR LOCATE(%s,u.email))
                     ORDER BY u.name,u.user_id LIMIT %s OFFSET %s""",
                  (role, role, g.query, g.query, limit, offset))
    return render_template("users.html", users=paged(result), role=role)


@site.post("/users/<int:uid>/<int:active>")
@access("admin")
def set_active(uid, active):
    if uid == g.user["user_id"] or active not in (0, 1):
        abort(400)
    # Serialize admin changes so two administrators cannot disable each other.
    admins = rows("SELECT user_id FROM users WHERE role='admin' AND active=1 FOR UPDATE")
    if g.user["user_id"] not in {a["user_id"] for a in admins}:
        abort(403)
    if not one("SELECT user_id FROM users WHERE user_id=%s FOR UPDATE", (uid,)):
        abort(404)
    execute("UPDATE users SET active=%s,session_version=session_version+1 WHERE user_id=%s",
            (active, uid))
    flash("Account activated." if active else "Account deactivated.", "success")
    return redirect(url_for(".users"))
