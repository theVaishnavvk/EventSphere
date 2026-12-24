"""Calendar queries and day-level reservation locks shared by Flask workers."""
from calendar import monthrange
from datetime import date, datetime
import re

from flask import abort, g, request, url_for

from accounts import access, site
from db import execute, one, planner_ready, rows
from demo import is_legacy_demo
from notifications import conflict


def lock_day():
    try:
        day = date.fromisoformat(request.form.get("date", ""))
    except ValueError:
        return
    if day.year < 1000 or day.isoformat() != request.form.get("date"):
        return
    # A concrete key also serializes the very first booking of an empty date.
    execute("""INSERT INTO schedule_days(schedule_date) VALUES(%s)
               ON DUPLICATE KEY UPDATE schedule_date=%s""", (day, day))
    one("SELECT schedule_date FROM schedule_days WHERE schedule_date=%s FOR UPDATE", (day,))


def validate_slot(values, existing):
    _, _, day, start, location, _, status, organizer = values
    raw = request.form.get("end_time", "").strip()
    if raw and (not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", raw) or raw <= start):
        raise ValueError("Enter an end time later than the start time on the same day.")
    if existing.get("demo_key") or status not in ("upcoming", "ongoing"):
        return raw or None
    if not raw and (not existing or existing.get("end_time") is not None
                    or existing["event_date"] != day or existing["location"] != location
                    or existing["starts"].strftime("%H:%M") != start
                    or existing["organizer_id"] != organizer):
        raise ValueError("Enter an end time for this booking.")
    # An unknown historical end is a point, never an invented duration.
    matches = rows("""SELECT e.event_id,e.title,e.location,e.organizer_id
                      FROM events e LEFT JOIN event_schedule s USING(event_id)
                      WHERE e.event_date=%s AND e.status IN ('upcoming','ongoing')
                      AND e.event_id<>%s AND s.demo_key IS NULL
                      AND (e.event_time=CAST(%s AS TIME)
                           OR (e.event_time<CAST(%s AS TIME) AND s.end_time>CAST(%s AS TIME))
                           OR (e.event_time>CAST(%s AS TIME) AND e.event_time<CAST(%s AS TIME)))""",
                   (day, existing.get("event_id", 0), start, start, start, start, raw or start))
    for other in matches:
        reason = None
        if " ".join(other["location"].split()).casefold() == " ".join(location.split()).casefold():
            reason = "Venue"
        elif organizer and organizer == other["organizer_id"]:
            reason = "Organizer"
        if reason:
            conflict(other, day, start, reason)
            raise ValueError(f"{reason} conflict with {other['title']}. Choose another time or date.")
    return raw or None


@site.get("/calendar")
@access()
def month():
    arg = request.args.get("month", "")
    if not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", arg):
        abort(400, "Use YYYY-MM.")
    year, number = map(int, arg.split("-"))
    first = date(year, number, 1)
    last = date(year, number, monthrange(year, number)[1])
    uid = g.user["user_id"] if g.user else 0
    staff = bool(g.user and g.user["role"] in ("admin", "organizer"))
    ready = planner_ready()
    fields = "s.end_time" if ready else "NULL AS end_time,e.description,e.max_participants"
    staff_fields = ",e.organizer_id,u.name AS organizer_name" if staff else ""
    staff_join = "LEFT JOIN users u ON u.user_id=e.organizer_id" if staff else ""
    join = "LEFT JOIN event_schedule s ON s.event_id=e.event_id" if ready else ""
    real = "AND s.demo_key IS NULL" if ready else ""
    items = rows(f"""SELECT e.event_id,e.title,e.event_date,e.event_time,{fields},e.location,e.status,
                           p.participant_id IS NOT NULL joined{staff_fields}
                    FROM events e {join}
                    {staff_join}
                    LEFT JOIN participants p ON p.event_id=e.event_id AND p.student_id=%s
                    WHERE e.event_date BETWEEN %s AND %s {real}
                    AND e.status IN ('upcoming','ongoing','completed')
                    ORDER BY e.event_date,e.event_time,e.event_id""", (uid, first, last))
    if not ready:
        items = [item for item in items if not is_legacy_demo(item)]
    for item in items:
        item.pop("description", None)
        item.pop("max_participants", None)
        item["date"] = item.pop("event_date").isoformat()
        for field in ("event_time", "end_time"):
            value = item[field]
            item[field] = (datetime.min + value).strftime("%H:%M") if value is not None else None
        item["url"] = url_for(".event_details", event_id=item["event_id"])
    return {"month": arg, "events": items, "availability": ready, "issue": g.planner_issue}


def next_event():
    if not g.user or g.user["role"] == "admin":
        return None
    scope = ("e.organizer_id=%s" if g.user["role"] == "organizer" else
             "EXISTS (SELECT 1 FROM participants p WHERE p.event_id=e.event_id AND p.student_id=%s)")
    return one(f"""SELECT e.event_id,e.title,e.location,TIMESTAMP(e.event_date,e.event_time) starts
                   FROM events e WHERE e.status='upcoming' AND e.event_date>=CURDATE()
                   AND TIMESTAMP(e.event_date,e.event_time)>NOW() AND {scope}
                   ORDER BY e.event_date,e.event_time,e.event_id LIMIT 1""", (g.user["user_id"],))
