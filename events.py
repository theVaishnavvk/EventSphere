from datetime import datetime, time, timedelta, timezone

from flask import abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import IntegrityError

from accounts import access, dashboard, page_args, paged, site
from db import execute, one, rows

STATUSES = ("upcoming", "ongoing", "completed", "cancelled")

# Read-only examples have slugs, never database IDs or registration actions.
SAMPLES = {
    "campus-hackathon": dict(
        title="24-Hour Campus Hackathon", status="ongoing", days=0, event_time=time(0),
        location="Innovation Lab", organizer_name="Coding Club",
        description="Teams are building tools for campus life. Stop by the lab for prototype demos at 8 PM.",
        max_participants=80, enrolled=72),
    "theatre-auditions": dict(
        title="Annual Theatre Fest Auditions", status="upcoming", days=4, event_time=time(16, 30),
        location="Black Box Theatre", organizer_name="Dramatics Society",
        description="Prepare a two-minute monologue in any language. The casting team will assign individual audition slots.",
        max_participants=32, enrolled=21, applicants=15),
    "printmaking": dict(
        title="Block Printing Workshop", status="upcoming", days=9, event_time=time(10),
        location="Fine Arts Studio", organizer_name="Fine Arts Club",
        description="Carve a small stamp and print a cotton tote bag. The studio provides all tools, inks and fabric.",
        max_participants=24, enrolled=17),
    "quiz-finals": dict(
        title="Interdepartmental Quiz Finals", status="completed", days=-3, event_time=time(14),
        location="Seminar Hall B", organizer_name="Quiz Society",
        description="Eight teams of three competed over six rounds, with a tie-breaker deciding the final score.",
        max_participants=24, enrolled=24, attended=24),
    "lake-walk": dict(
        title="Lakeside Bird Walk", status="cancelled", days=2, event_time=time(6, 30),
        location="North Gate", organizer_name="Nature Club",
        description="The lakeside trail is closed for repairs. The club has cancelled the walk and will announce a new date.",
        max_participants=30, enrolled=19),
}


def sample_event(slug):
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    data = SAMPLES[slug]
    return dict(data, slug=slug, event_date=today + timedelta(days=data["days"]))


@site.get("/sample_events/<slug>")
@access()
def sample_details(slug):
    if slug not in SAMPLES:
        abort(404)
    return render_template("event_details.html", event=sample_event(slug))


INSERT_EVENT = """INSERT INTO events(title,description,event_date,event_time,location,
                  max_participants,status,organizer_id,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
OPEN = "e.status='upcoming' AND e.event_date>=CURDATE() AND TIMESTAMP(e.event_date,e.event_time)>NOW()"
SELECT_EVENT = f"""
    SELECT e.*, u.name AS organizer_name, creator.role AS creator_role,
           (SELECT COUNT(*) FROM participants p WHERE p.event_id=e.event_id) AS enrolled,
           m.participant_id AS joined, m.attendance,
           {OPEN} AS bookable
    FROM events e JOIN users creator ON creator.user_id=e.created_by
    LEFT JOIN users u ON u.user_id=e.organizer_id
    LEFT JOIN participants m ON m.event_id=e.event_id AND m.student_id=%s
"""


def current_id():
    return g.user["user_id"] if g.user else 0


def prepare_event(event):
    event["can_manage"] = g.user is not None and (
        g.user["role"] == "admin" or
        (g.user["role"] == "organizer" and event["organizer_id"] == current_id())
    )
    event["remaining"] = (event["max_participants"] - event["enrolled"]
                          if event["max_participants"] is not None else None)
    if event["joined"]:
        event["reason"] = "Already registered"
    elif not event["bookable"]:
        event["reason"] = "Registration closed"
    elif not event["remaining"]:
        event["reason"] = "Event full"
    return event


def get_event(event_id, manage=False):
    if request.method == "POST":
        if not one("SELECT event_id FROM events WHERE event_id=%s FOR UPDATE", (event_id,)):
            abort(404)
    event = one(SELECT_EVENT + " WHERE e.event_id=%s", (current_id(), event_id))
    if not event:
        abort(404)
    prepare_event(event)
    if manage and not event["can_manage"]:
        abort(403)
    return event


def listing(view):
    limit, offset = page_args()
    filters, args = [], [current_id()]
    statuses = STATUSES + ("archived",)
    stats = {}
    suggestions = []
    samples = []
    if view == "home":
        statuses = STATUSES
        if request.args.get("status") not in ("completed", "cancelled"):
            filters.append(f"(({OPEN}) OR (e.status='ongoing' AND e.event_date=CURDATE()))")
    elif view == "student":
        filters.append("m.participant_id IS NOT NULL")
        if not offset and not g.query and not request.args.get("status"):
            suggestions = rows(SELECT_EVENT + f"""
                WHERE {OPEN} AND m.participant_id IS NULL
                HAVING enrolled < e.max_participants
                ORDER BY e.event_date, e.event_time, e.event_id LIMIT 3
            """, (current_id(),))
    else:
        scope, params = "", ()
        if view == "organizer":
            filters.append("e.organizer_id=%s")
            args.append(current_id())
            scope, params = " WHERE e.organizer_id=%s", (current_id(),)
        stats["Events"] = one("SELECT COUNT(*) n FROM events e" + scope, params)["n"]
        stats["Registrations"] = one(
            "SELECT COUNT(*) n FROM events e JOIN participants p USING(event_id)" + scope, params)["n"]
        if view == "admin":
            counts = {r["role"]: r["n"] for r in rows("SELECT role,COUNT(*) n FROM users GROUP BY role")}
            for role in ("student", "organizer", "admin"):
                stats[role.title() + "s"] = counts.get(role, 0)
    status = request.args.get("status", "")
    if status:
        if status not in statuses:
            abort(400)
        filters.append("e.status=%s")
        args.append(status)
    if g.query:
        filters.append("(LOCATE(%s,e.title) OR LOCATE(%s,e.location))")
        args.extend([g.query, g.query])
    where = " WHERE " + " AND ".join(filters) if filters else ""
    direction = "DESC" if request.args.get("sort") == "latest" else "ASC"
    if view == "home" and not offset:
        query = g.query.casefold()
        samples = [sample_event(slug) for slug, event in SAMPLES.items()
                   if (not status or event["status"] == status)
                   and (query in event["title"].casefold() or query in event["location"].casefold())]
        samples.sort(key=lambda event: event["event_date"], reverse=direction == "DESC")
    order = f" ORDER BY e.event_date {direction}, e.event_time {direction}, e.event_id LIMIT %s OFFSET %s"
    result = rows(SELECT_EVENT + where + order, (*args, limit, offset))
    return render_template("events.html", view=view, stats=stats, statuses=statuses, samples=samples,
                           suggestions=[prepare_event(e) for e in suggestions],
                           events=[prepare_event(e) for e in paged(result)])


@site.get("/")
@access()
def home():
    return listing("home")


@site.get("/admin_dashboard")
@access("admin")
def admin_dashboard():
    return listing("admin")


@site.get("/organizer_dashboard")
@access("organizer")
def organizer_dashboard():
    return listing("organizer")


@site.get("/my_events")
@access("student")
def my_events():
    return listing("student")


@site.get("/event_details/<int:event_id>")
@access()
def event_details(event_id):
    event = get_event(event_id)
    return render_template("event_details.html", event=event)


def event_values(existing):
    data = request.form
    title, location, description = (data.get(k, "").strip() for k in ("title", "location", "description"))
    if not title or not location or max(len(title), len(location)) > 150 or len(description) > 5000:
        raise ValueError("Provide a title and location up to 150 characters and a description up to 5,000.")
    try:
        start = datetime.strptime(data.get("date", "") + " " + data.get("time", ""), "%Y-%m-%d %H:%M")
        if start.year < 1000:
            raise ValueError
    except ValueError:
        raise ValueError("Enter a valid date and start time.") from None
    status = data.get("status", "")
    now = one("SELECT NOW() AS local_now")["local_now"]
    if status not in STATUSES:
        raise ValueError("Choose an event status.")
    if status == "upcoming" and start <= now:
        raise ValueError("An upcoming event must start in the future.")
    if status == "ongoing" and (start.date() != now.date() or start > now):
        raise ValueError("An ongoing event must have started today.")
    if status == "completed" and start > now:
        raise ValueError("A completed event cannot start in the future.")
    capacity = data.get("max_participants", type=int)
    minimum = max(1, existing.get("enrolled", 0))
    if not data.get("max_participants", "").isdecimal() or not capacity or not minimum <= capacity <= 2147483647:
        raise ValueError(f"Enter a capacity from {minimum} to 2,147,483,647.")
    owner = current_id()
    if g.user["role"] == "admin":
        if existing.get("organizer_id") and "organizer_id" not in data:
            raise ValueError("Choose an organizer or select Campus administration.")
        owner = data.get("organizer_id", "") or None
        if owner:
            if (not owner.isascii() or not owner.isdigit() or len(owner) > 10 or
                    not one("""SELECT user_id FROM users WHERE user_id=%s AND role='organizer'
                               AND active=1 FOR UPDATE""", (owner,))):
                raise ValueError("Select an active organizer or leave the event unassigned.")
    elif "organizer_id" in data and data["organizer_id"] != str(owner):
        abort(403)
    return title, description, start.date(), start.strftime("%H:%M"), location, capacity, status, owner


@site.route("/add_event", methods=["GET", "POST"])
@site.route("/edit_event/<int:event_id>", methods=["GET", "POST"])
@access("admin", "organizer")
def event_form(event_id=None):
    event = get_event(event_id, manage=True) if event_id is not None else {}
    if event.get("status") == "archived":
        abort(403)
    if request.method == "POST":
        try:
            values = event_values(event)
        except ValueError as exc:
            flash(str(exc), "error")
        else:
            if event:
                execute("""UPDATE events SET title=%s,description=%s,event_date=%s,event_time=%s,
                           location=%s,max_participants=%s,status=%s,organizer_id=%s WHERE event_id=%s""",
                        (*values, event_id))
            else:
                execute(INSERT_EVENT, (*values, current_id()))
            flash("Event updated." if event else "Event created.", "success")
            return dashboard()
    organizers = []
    if g.user["role"] == "admin":
        organizers = rows("SELECT user_id,name,email FROM users WHERE role='organizer' AND active=1 ORDER BY name")
    return render_template("event_form.html", event=event, organizers=organizers, statuses=STATUSES)


@site.post("/delete_event/<int:event_id>")
@access("admin")
def delete_event(event_id):
    get_event(event_id, manage=True)
    execute("DELETE FROM events WHERE event_id=%s", (event_id,))
    flash("Event and registrations deleted.", "success")
    return dashboard()


@site.route("/register_event/<int:event_id>", methods=["GET", "POST"])
@access("student")
def register_event(event_id):
    event = get_event(event_id)
    if "reason" in event:
        flash(event["reason"], "info")
    elif request.method == "GET":
        return render_template("event_details.html", event=event, confirm=True)
    else:
        try:
            execute("INSERT INTO participants(event_id,student_id) VALUES(%s,%s)", (event_id, current_id()))
        except IntegrityError as exc:
            if exc.errno != 1062:
                raise
            flash("Already registered.", "info")
        else:
            flash("Registration confirmed.", "success")
    return redirect(url_for(".event_details", event_id=event_id))
