import csv
from io import StringIO

from flask import Response, abort, flash, redirect, render_template, request, url_for

from accounts import access, page_args, paged, site
from db import execute, one, planner_ready, rows
from events import get_event
from profiles import STUDENT_FIELDS

ATTENDANCE = {None: "Not marked", 0: "Absent", 1: "Present"}
STUDENT_HEADERS = ["Name", "Stream", "Academic Year", "Roll Number", "Phone/WhatsApp", "Email"]
ROSTER = f"""SELECT p.student_id,{STUDENT_FIELDS},p.registered_at,p.attendance
            FROM participants p JOIN users u ON p.student_id=u.user_id
            LEFT JOIN student_profiles s ON s.user_id=u.user_id
            WHERE p.event_id=%s ORDER BY u.name,p.student_id"""


@site.get("/participants/<int:event_id>")
@access("admin", "organizer")
def participants(event_id):
    event = get_event(event_id, manage=True)
    limit, offset = page_args()
    counts = one("""SELECT COUNT(*) AS total,COUNT(IF(attendance=1,1,NULL)) AS present,
                    COUNT(IF(attendance=0,1,NULL)) AS absent,
                    COUNT(*)-COUNT(attendance) AS unmarked FROM participants WHERE event_id=%s""", (event_id,))
    result = rows(ROSTER + " LIMIT %s OFFSET %s", (event_id, limit, offset))
    return render_template("participants.html", event=event, counts=counts, people=paged(result))


@site.post("/mark_attendance/<int:event_id>/<int:student_id>/<status>")
@access("admin", "organizer")
def mark_attendance(event_id, student_id, status):
    get_event(event_id, manage=True)
    states = {"1": 1, "0": 0, "clear": None}
    if status not in states:
        abort(400)
    if not one("SELECT participant_id FROM participants WHERE event_id=%s AND student_id=%s FOR UPDATE",
               (event_id, student_id)):
        abort(404)
    execute("UPDATE participants SET attendance=%s WHERE event_id=%s AND student_id=%s",
            (states[status], event_id, student_id))
    flash("Attendance updated.", "success")
    return redirect(url_for(".participants", event_id=event_id, page=request.args.get("page", 1, type=int)))


@site.post("/participants/<int:event_id>/<int:student_id>/remove")
@access("admin")
def remove(event_id, student_id):
    get_event(event_id, manage=True)
    if not execute("DELETE FROM participants WHERE event_id=%s AND student_id=%s",
                   (event_id, student_id)).rowcount:
        abort(404)
    if planner_ready():
        execute("""DELETE FROM notifications WHERE event_id=%s AND user_id=%s
                   AND kind IN ('reminder','confirmed','updated','cancelled')""", (event_id, student_id))
    flash("Registration removed.", "success")
    return redirect(url_for(".participants", event_id=event_id))


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + value
    return value


def download(filename, headers, data):
    output = StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(headers)
    for row in data:
        writer.writerow([safe_cell(cell) for cell in row])
    return Response(output.getvalue().encode("utf-8-sig"), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'})


@site.get("/export_participants/<int:event_id>")
@access("admin", "organizer")
def export_participants(event_id):
    get_event(event_id, manage=True)
    people = rows(ROSTER, (event_id,))
    return download(f"event_{event_id}_participants", [*STUDENT_HEADERS, "Registered (IST)", "Attendance"],
                    ((p["name"], p["stream"], p["academic_year"], p["roll_number"], p["phone"],
                      p["email"], p["registered_at"], ATTENDANCE[p["attendance"]]) for p in people))


@site.get("/reports/<kind>")
@access("admin")
def reports(kind):
    if kind == "events":
        result = rows("""SELECT e.event_id,e.title,e.event_date,e.status,COUNT(p.student_id) enrolled,
                         COUNT(IF(p.attendance=1,1,NULL)) present FROM events e
                         LEFT JOIN participants p USING(event_id)
                         GROUP BY e.event_id,e.title,e.event_date,e.status ORDER BY e.event_id""")
        headers = ["Event ID", "Title", "Date", "Status", "Registered", "Present"]
    elif kind == "students":
        result = rows(f"""SELECT u.user_id,{STUDENT_FIELDS},COUNT(p.event_id) enrolled,
                         COUNT(IF(p.attendance=1,1,NULL)) present FROM users u
                         LEFT JOIN student_profiles s ON s.user_id=u.user_id
                         LEFT JOIN participants p ON u.user_id=p.student_id
                         WHERE u.role='student' GROUP BY u.user_id,{STUDENT_FIELDS} ORDER BY u.user_id""")
        headers = ["Student ID", *STUDENT_HEADERS, "Registered", "Present"]
    else:
        abort(404)
    return download(kind, headers, (r.values() for r in result))
