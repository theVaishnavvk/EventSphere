from datetime import datetime, timedelta

from flask import abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import IntegrityError

from accounts import access, dashboard, page_args, paged, site
from db import execute, one, planner_ready, rows
from demo import EVENTS, SAMPLES, sample_note, saved_sample_slug
from notifications import event_saved, registered
from scheduling import lock_day, next_event, validate_slot

STATUSES = ("upcoming", "ongoing", "completed", "cancelled")


def sample_event(slug, today):
    data = SAMPLES[slug]
    event = dict(data, slug=slug, event_date=today + timedelta(days=data["days"]),
                 bookable=data["status"] in ("upcoming", "ongoing"), joined=False, organizer_id=None)
    return prepare_event(event)


def scheduled_samples():
    if not planner_ready():
        return {}
    # Keep the saved occurrence (even if cancelled) until its date passes.
    saved = rows("""SELECT e.event_id,s.demo_key FROM events e JOIN event_schedule s USING(event_id)
                    WHERE e.event_date>=CURDATE() AND s.demo_key IS NOT NULL
                    ORDER BY e.event_date,e.event_id""")
    result = {}
    for event in saved:
        result.setdefault(event["demo_key"], event["event_id"])
    return result


def find_sample(slug, booking=False):
    if slug not in SAMPLES:
        abort(404)
    sample = sample_event(slug, one("SELECT CURDATE() AS today")["today"])
    if not sample["bookable"]:
        if booking:
            abort(404)
        return sample
    if booking:
        if not planner_ready():
            abort(503, "Sample reservations are temporarily unavailable.")
        # Serialize simultaneous first reservations before looking for a saved event.
        admin = one("""SELECT user_id FROM users WHERE role='admin' AND active=1
                       ORDER BY user_id LIMIT 1 FOR UPDATE""")
    eid = scheduled_samples().get(slug)
    if eid:
        sample = get_event(eid)
    if not booking:
        return sample
    if request.form.get("date") != sample["event_date"].isoformat():
        abort(409, "The event date has changed. Reopen the event to check the new date.")
    if eid:
        return sample
    if not admin:
        abort(409, "An administrator must be active to open this sample event.")
    # Only the remaining seats are available online. No fictional student records.
    description = sample["description"] + "\n\n" + sample_note(sample)
    eid = execute(INSERT_EVENT, (sample["title"], description, sample["event_date"], sample["event_time"],
                                 sample["location"], sample["remaining"], sample["status"], None,
                                 admin["user_id"])).lastrowid
    execute("INSERT INTO event_schedule(event_id,demo_key) VALUES(%s,%s)", (eid, slug))
    return get_event(eid)


@site.get("/sample_events/<slug>")
@access()
def sample_details(slug):
    return render_template("event_details.html", event=find_sample(slug))


INSERT_EVENT = """INSERT INTO events(title,description,event_date,event_time,location,
                  max_participants,status,organizer_id,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
OPEN = """((e.status='upcoming' AND e.event_date>=CURDATE())
           OR (e.status='ongoing' AND e.event_date=CURDATE()))"""


def select_event():
    schedule = planner_ready()
    fields = "s.end_time,s.demo_key" if schedule else "NULL AS end_time,NULL AS demo_key"
    join = "LEFT JOIN event_schedule s ON s.event_id=e.event_id" if schedule else ""
    return f"""
    SELECT e.*, u.name AS organizer_name, creator.role AS creator_role,
           {fields},TIMESTAMP(e.event_date,e.event_time) starts,
           (SELECT COUNT(*) FROM participants p WHERE p.event_id=e.event_id) AS enrolled,
           m.participant_id AS joined, m.attendance,
           {OPEN} AS bookable
    FROM events e JOIN users creator ON creator.user_id=e.created_by
    {join}
    LEFT JOIN users u ON u.user_id=e.organizer_id
    LEFT JOIN participants m ON m.event_id=e.event_id AND m.student_id=%s
"""


def current_id():
    return g.user["user_id"] if g.user else 0


def prepare_event(event):
    if g.get("planner_issue") and "event_id" in event:
        event["demo_key"] = saved_sample_slug(event)
    event["can_manage"] = "event_id" in event and g.user is not None and (
        g.user["role"] == "admin" or
        (g.user["role"] == "organizer" and event["organizer_id"] == current_id())
    )
    event["remaining"] = (event["max_participants"] - event["enrolled"]
                          if event["max_participants"] is not None else None)
    # The public totals include the sample's original seats. Staff edit the
    # online allocation and their rosters contain only actual registrations.
    event["confirmed"] = event["enrolled"]
    event["capacity"] = event["max_participants"]
    slug = event.get("demo_key")
    event["is_sample"] = bool(slug or event.get("slug"))
    if slug in SAMPLES and event["capacity"]:
        sample = SAMPLES[slug]
        event["confirmed"] += sample["enrolled"]
        event["capacity"] += sample["enrolled"]
        event["applicants"] = sample.get("applicants")
        event["organizer_name"] = event["organizer_name"] or sample["organizer_name"]
    if event.get("slug") and event["bookable"] and not planner_ready():
        event["reason"] = "Sample reservations paused"
    elif event["joined"]:
        event["reason"] = "Already registered"
    elif not event["bookable"]:
        event["reason"] = "Registration closed"
    elif event["remaining"] is None or event["remaining"] <= 0:
        event["reason"] = "Event full"
    return event


def get_event(event_id, manage=False):
    if request.method == "POST":
        if not one("SELECT event_id FROM events WHERE event_id=%s FOR UPDATE", (event_id,)):
            abort(404)
    event = one(select_event() + " WHERE e.event_id=%s", (current_id(), event_id))
    if not event:
        abort(404)
    prepare_event(event)
    if manage and not event["can_manage"]:
        abort(403)
    return event


def campus_pulse():
    """Return dynamic, non-PII campus activity metrics excluding fictional demo events."""
    join = "LEFT JOIN event_schedule s ON s.event_id = e.event_id"
    real, args = "s.demo_key IS NULL", ()
    if not planner_ready():
        # Keep the same bounded aggregate queries during an upgrade. Match complete
        # seed records or an original sample note, never a title alone.
        join = ""
        matches, values = [], []
        for seed in EVENTS:
            matches.append("(e.title=%s AND e.description=%s AND e.event_time=%s "
                           "AND e.location=%s AND e.max_participants=%s)")
            values.extend(seed)
        for sample in SAMPLES.values():
            note = sample_note(sample)
            matches.append("(e.title=%s AND e.location=%s AND RIGHT(e.description,%s)=%s)")
            values.extend((sample["title"], sample["location"], len(note), note))
        real = "NOT COALESCE((" + " OR ".join(matches) + "),0)"
        args = tuple(values)

    summary = one(f"""
        SELECT
          COUNT(IF(e.status='upcoming' AND TIMESTAMP(e.event_date, e.event_time) > NOW(), 1, NULL)) AS upcoming,
          COUNT(IF(e.event_date = CURDATE() AND e.status IN ('upcoming','ongoing'), 1, NULL)) AS today,
          COUNT(IF(e.event_date BETWEEN CURDATE() AND CURDATE() + INTERVAL 6 DAY
                   AND e.status IN ('upcoming','ongoing'), 1, NULL)) AS this_week
        FROM events e
        {join}
        WHERE e.status IN ('upcoming','ongoing') AND e.event_date >= CURDATE() AND {real}
    """, args)
    registrations = one(f"""
        SELECT COUNT(*) AS total
        FROM participants p
        JOIN events e ON e.event_id = p.event_id
        {join}
        WHERE {real}
    """, args)["total"]
    announced = rows(f"""
        SELECT e.event_id, e.title, e.event_date, e.event_time, e.location, e.status
        FROM events e
        {join}
        WHERE e.status IN ('upcoming','ongoing') AND e.event_date >= CURDATE() AND {real}
        ORDER BY e.event_id DESC LIMIT 3
    """, args)
    limited = rows(f"""
        SELECT e.event_id, e.title, e.event_date, e.event_time, e.location,
               e.max_participants - COUNT(p.participant_id) AS remaining, e.max_participants
        FROM events e
        {join}
        LEFT JOIN participants p ON p.event_id = e.event_id
        WHERE {OPEN} AND e.max_participants IS NOT NULL AND {real}
        GROUP BY e.event_id, e.title, e.event_date, e.event_time, e.location, e.max_participants
        HAVING remaining BETWEEN 1 AND GREATEST(5, FLOOR(e.max_participants * 0.2))
        ORDER BY remaining ASC, e.event_date ASC, e.event_time ASC LIMIT 3
    """, args)
    recent_regs = rows(f"""
        SELECT p.registered_at, e.event_id, e.title, e.location
        FROM participants p
        JOIN events e ON e.event_id = p.event_id
        {join}
        WHERE {real}
        ORDER BY p.registered_at DESC, p.participant_id DESC LIMIT 4
    """, args)

    activity = [
        {
            "kind": "registration",
            "label": "Student registered",
            "title": r["title"],
            "url": url_for(".event_details", event_id=r["event_id"]),
            "when": r["registered_at"].strftime("%d %b, %I:%M %p IST"),
        }
        for r in recent_regs
    ]
    if len(activity) < 4:
        seen_ids = {r["event_id"] for r in recent_regs}
        for e in announced:
            if len(activity) >= 4:
                break
            if e["event_id"] not in seen_ids:
                activity.append({
                    "kind": "announced",
                    "label": "Event announced",
                    "title": e["title"],
                    "url": url_for(".event_details", event_id=e["event_id"]),
                    "when": "Event on " + e["event_date"].strftime("%d %b %Y"),
                })

    return {
        "upcoming": summary["upcoming"],
        "today": summary["today"],
        "this_week": summary["this_week"],
        "registrations": registrations,
        "announced": announced,
        "limited": limited,
        "activity": activity,
    }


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
            filters.append(OPEN)
    elif view == "student":
        filters.append("m.participant_id IS NOT NULL")
        if not offset and not g.query and not request.args.get("status"):
            suggestions = rows(select_event() + f"""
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
        today = one("SELECT CURDATE() AS today")["today"]
        saved = scheduled_samples()
        samples = [sample_event(slug, today) for slug, event in SAMPLES.items()
                   if slug not in saved
                   and (not status or event["status"] == status)
                   and (query in event["title"].casefold() or query in event["location"].casefold())]
        samples.sort(key=lambda event: event["event_date"], reverse=direction == "DESC")
    order = f" ORDER BY e.event_date {direction}, e.event_time {direction}, e.event_id LIMIT %s OFFSET %s"
    result = rows(select_event() + where + order, (*args, limit, offset))
    pulse = campus_pulse() if view == "home" and not status and not g.query and g.page == 1 else None
    return render_template("events.html", view=view, stats=stats, statuses=statuses, samples=samples,
                           pulse=pulse, next_up=next_event(),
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
        if (start.year < 1000 or start.date().isoformat() != data.get("date")
                or start.strftime("%H:%M") != data.get("time")):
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
    return title, description, start.date(), start.strftime("%H:%M"), location, capacity, status, int(owner) if owner else None


@site.route("/add_event", methods=["GET", "POST"])
@site.route("/edit_event/<int:event_id>", methods=["GET", "POST"])
@access("admin", "organizer")
def event_form(event_id=None):
    if not planner_ready():
        abort(503, "Scheduling is paused until venue and organizer availability can be verified.")
    if request.method == "POST":
        lock_day()
    event = get_event(event_id, manage=True) if event_id is not None else {}
    if event.get("status") == "archived":
        abort(403)
    if request.method == "POST":
        try:
            values = event_values(event)
            end_time = validate_slot(values, event)
        except ValueError as exc:
            flash(str(exc), "error")
        else:
            if event:
                execute("""UPDATE events SET title=%s,description=%s,event_date=%s,event_time=%s,
                           location=%s,max_participants=%s,status=%s,organizer_id=%s WHERE event_id=%s""",
                        (*values, event_id))
            else:
                event_id = execute(INSERT_EVENT, (*values, current_id())).lastrowid
            execute("""INSERT INTO event_schedule(event_id,end_time) VALUES(%s,%s)
                       ON DUPLICATE KEY UPDATE end_time=%s""", (event_id, end_time, end_time))
            event_saved(get_event(event_id), event)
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
@site.route("/sample_events/<slug>/register", methods=["GET", "POST"])
@access("student")
def register_event(event_id=None, slug=None):
    if slug is not None:
        event = find_sample(slug, booking=request.method == "POST")
        if "reason" in event and "event_id" not in event:
            abort(404)
        event_id = event.get("event_id")
    else:
        event = get_event(event_id)
    if "reason" in event:
        flash(event["reason"], "info")
    elif request.method == "GET":
        return render_template("event_details.html", event=event, confirm=True)
    else:
        try:
            participant_id = execute("INSERT INTO participants(event_id,student_id) VALUES(%s,%s)",
                                     (event_id, current_id())).lastrowid
        except IntegrityError as exc:
            if exc.errno != 1062:
                raise
            flash("Already registered.", "info")
        else:
            if planner_ready():
                registered(event, participant_id)
            flash("Registration confirmed.", "success")
    return redirect(url_for(".event_details", event_id=event_id))
