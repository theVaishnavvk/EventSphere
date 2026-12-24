"""Transactional event notices and on-demand, per-user reminders (MySQL session time is IST)."""
from secrets import token_hex

from flask import abort, g, request, url_for

from accounts import access, site
from db import execute, one, planner_ready, rows


def deliver(eid, kind, title, message, audience, args=(), key=None):
    # audience is a fixed internal SQL predicate. Never include participant contact data.
    execute(f"""INSERT INTO notifications(user_id,event_id,audience,kind,dedupe_key,title,message)
                SELECT u.user_id,%s,u.role,%s,%s,%s,%s FROM users u
                WHERE u.active=1 AND ({audience})
                ON DUPLICATE KEY UPDATE dedupe_key=notifications.dedupe_key""",
            (eid, kind, key or token_hex(16), title, message, *args))


def summary(event):
    return (f"{event['title']} · {event['starts']:%d %b %Y, %I:%M %p} IST"
            f" · {event['location']}")


def event_saved(event, previous):
    eid = event["event_id"]
    if not previous:
        if not event["demo_key"]:
            audience = "u.role IN ('admin','student')" if event["bookable"] else "u.role='admin'"
            deliver(eid, "created", "New event", summary(event), audience, key=f"created-{eid}")
        return
    changed = {k for k in ("title", "description", "starts", "end_time", "status", "location",
                           "organizer_id", "max_participants") if event[k] != previous[k]}
    if not changed:
        return
    if "organizer_id" in changed:
        execute("DELETE FROM notifications WHERE event_id=%s AND audience='organizer'", (eid,))
    if changed & {"title", "starts", "location", "status"}:
        execute("DELETE FROM notifications WHERE event_id=%s AND kind='reminder'", (eid,))
    cancelled = event["status"] == "cancelled"
    audience, args = "u.role='admin'", []
    if changed & {"starts", "end_time", "location", "status", "title"}:
        audience += """ OR (u.role='student' AND EXISTS
                        (SELECT 1 FROM participants p WHERE p.student_id=u.user_id AND p.event_id=%s))"""
        args.append(eid)
        if "organizer_id" not in changed and event.get("organizer_id") and event["organizer_id"] != g.user["user_id"]:
            audience += " OR (u.role='organizer' AND u.user_id=%s)"
            args.append(event["organizer_id"])
    deliver(eid, "cancelled" if cancelled else "updated",
            "Event cancelled" if cancelled else "Event updated", summary(event), audience, tuple(args))


def registered(event, participant_id):
    eid = event["event_id"]
    deliver(eid, "confirmed", "Registration confirmed", summary(event),
            "u.user_id=%s", (g.user["user_id"],), f"confirmed-{participant_id}")
    deliver(eid, "registration", "New participant", f"A student joined {event['title']}.",
            "u.role='admin' OR (u.role='organizer' AND u.user_id=%s)",
            (event["organizer_id"],), f"registration-{participant_id}")


def conflict(other, day, start, reason):
    # One alert per attempted slot and conflicting event, even on repeated submits.
    deliver(other["event_id"], "conflict", "Scheduling conflict",
            f"{day:%d %b %Y}, {start} IST · {reason} overlaps {other['title']}.",
            "u.role='admin' OR (u.role='organizer' AND u.user_id=%s)", (g.user["user_id"],),
            f"conflict-{g.user['user_id']}-{other['event_id']}-{day}-{start}-{reason}")


def reminders():
    uid, role = g.user["user_id"], g.user["role"]
    if role == "admin":
        return
    scope = ("e.organizer_id=%s" if role == "organizer" else
             "EXISTS (SELECT 1 FROM participants p WHERE p.event_id=e.event_id AND p.student_id=%s)")
    # Pick only the most relevant window if the user first opens the site in the last hour.
    due = f"""SELECT e.event_id,e.title,e.location,TIMESTAMP(e.event_date,e.event_time) starts,
                     IF(TIMESTAMP(e.event_date,e.event_time)<=NOW()+INTERVAL 1 HOUR,1,24) hours_left
              FROM events e WHERE {scope} AND e.status='upcoming'
              AND e.event_date BETWEEN CURDATE() AND CURDATE()+INTERVAL 1 DAY
              AND TIMESTAMP(e.event_date,e.event_time)>NOW()
              AND TIMESTAMP(e.event_date,e.event_time)<=NOW()+INTERVAL 24 HOUR"""
    pending = rows(f"""SELECT d.event_id FROM ({due}) d
                       WHERE NOT EXISTS (SELECT 1 FROM notifications n WHERE n.user_id=%s
                         AND n.dedupe_key=CONCAT('due-',d.event_id,'-',d.hours_left))
                       ORDER BY d.event_id LIMIT 20""", (uid, uid))
    for item in pending:
        eid = item["event_id"]
        # Recheck eligibility after waiting for a concurrent edit, removal or poll.
        one("SELECT event_id FROM events WHERE event_id=%s FOR UPDATE", (eid,))
        event = one(due + " AND e.event_id=%s", (uid, eid))
        if event:
            hours = event["hours_left"]
            deliver(eid, "reminder", "Starts within an hour" if hours == 1 else "Starts within 24 hours",
                    summary(event), "u.user_id=%s", (uid,), f"due-{eid}-{hours}")


@site.post("/notifications")
@access("student", "organizer", "admin")
def inbox():
    if not planner_ready():
        return {"unavailable": True}, 503
    uid, role = g.user["user_id"], g.user["role"]
    action = request.form.get("action", "sync")
    if action == "read":
        nid = request.form.get("id", type=int)
        if not nid or not 0 < nid <= 2147483647:
            abort(400)
        execute("""UPDATE notifications SET read_at=NOW()
                   WHERE notification_id=%s AND user_id=%s AND audience=%s AND read_at IS NULL""",
                (nid, uid, role))
    elif action == "all":
        execute("""UPDATE notifications SET read_at=NOW()
                   WHERE user_id=%s AND audience=%s AND read_at IS NULL""", (uid, role))
    elif action == "sync":
        reminders()
    else:
        abort(400)
    scope = """FROM notifications n JOIN events e ON e.event_id=n.event_id
               WHERE n.user_id=%s AND n.audience=%s
               AND (n.audience!='organizer' OR n.kind='conflict' OR e.organizer_id=n.user_id)
               AND (n.kind!='reminder' OR (e.status='upcoming' AND TIMESTAMP(e.event_date,e.event_time)>NOW()
                    AND (n.audience!='student' OR EXISTS (SELECT 1 FROM participants p
                         WHERE p.student_id=n.user_id AND p.event_id=n.event_id))))"""
    count = one("SELECT COUNT(*) total " + scope + " AND n.read_at IS NULL", (uid, role))
    items = rows("""SELECT n.notification_id id,n.title,n.message,n.kind,n.created_at,n.event_id,
                   n.read_at IS NULL unread """ + scope +
                 " ORDER BY n.read_at IS NULL DESC,n.notification_id DESC LIMIT 12", (uid, role))
    for item in items:
        item["created_at"] = item["created_at"].strftime("%d %b %Y, %I:%M %p IST")
        item["url"] = url_for(".event_details", event_id=item.pop("event_id"))
    return {"unread": count["total"], "items": items}
