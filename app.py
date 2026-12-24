import secrets
from datetime import datetime, timedelta, timezone

import click
from flask import Flask, abort, render_template, request, session, url_for
from mysql.connector import Error
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from accounts import DASH, site
from config import settings
from db import transaction
from demo import seed_demo_events
from participants import ATTENDANCE
from profiles import PHOTO_LIMIT


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def clock(value, form=False):
    if value is None:
        return "" if form else "Unknown"
    if isinstance(value, timedelta):
        value = datetime.min + value
    return value.strftime("%H:%M" if form else "%I:%M %p")


def create_app(options=None):
    # Mirror the CDN's /static URLs when running Flask locally.
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    app.config.update(options or settings())
    app.register_blueprint(site)
    app.cli.add_command(seed_demo_events)
    app.jinja_env.globals.update(csrf_token=csrf_token, dashboards=DASH, attendance=ATTENDANCE)
    app.jinja_env.filters["clock"] = clock
    ist = timezone(timedelta(hours=5, minutes=30))
    app.jinja_env.globals["ist_today"] = lambda: datetime.now(ist).date().isoformat()

    @app.template_global()
    def page_url(page):
        filters = {key: request.args[key] for key in ("q", "status", "role", "sort") if key in request.args}
        return url_for(request.endpoint, page=page, **request.view_args, **filters)

    @app.before_request
    def protect():
        for value in (request.view_args or {}).values():
            if isinstance(value, int) and value > 2147483647:
                abort(404)
        if request.method == "POST":
            if request.endpoint == "site.profile":
                request.max_content_length = PHOTO_LIMIT + 128 * 1024
                request.max_form_memory_size = 128 * 1024
            token = request.form.get("csrf_token", "")
            if not token or not token.isascii() or not secrets.compare_digest(token, session.get("_csrf", "")):
                abort(400, "The form expired. Reload the page and try again.")

    @app.after_request
    def secure(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.errorhandler(HTTPException)
    def http_error(exc):
        response = exc.get_response()
        response.set_data(render_template("error.html", code=exc.code, message=exc.description))
        return response

    @app.errorhandler(Error)
    def database_error(exc):
        app.logger.error("MySQL error number %s", exc.errno)
        session.pop("_flashes", None)
        return render_template("error.html", code=503, message="Database unavailable. Please try again."), 503

    @app.cli.command("reset-password")
    @click.argument("email")
    @click.password_option()
    def reset_password(email, password):
        """Set a new password locally and invalidate existing sessions."""
        if len(password.strip()) < 10 or len(password) > 128:
            raise click.ClickException("Use 10 to 128 characters.")
        with transaction(app.config["DB"]) as cur:
            cur.execute("UPDATE users SET password_hash=%s,session_version=session_version+1 WHERE email=%s",
                        (generate_password_hash(password), email.strip().lower()))
            if not cur.rowcount:
                raise click.ClickException("Account not found.")
        click.echo("Password changed.")

    return app


if __name__ == "__main__":
    create_app().run(debug=False)
