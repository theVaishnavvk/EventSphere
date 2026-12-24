"""Optional sample calendar for a local demonstration."""
import random
from datetime import timedelta

import click
from flask import current_app
from flask.cli import with_appcontext

from db import transaction
from events import INSERT_EVENT


EVENTS = (
    ("Robotics Lab Open House", "Build a line-following robot in pairs. Kits and tools are provided.",
     "10:00", "Engineering Block, Lab 3", 32),
    ("Campus Photo Walk", "Explore the gardens at golden hour and share your favourite shot. Bring a phone or camera.",
     "16:30", "Library Steps", 25),
    ("Interdepartmental Quiz", "Test your knowledge of music, sport and science. Join solo and form teams on arrival.",
     "14:00", "Seminar Hall B", 60),
    ("Open Mic Evening", "Perform a poem, a song or five minutes of comedy, or come along to cheer on your friends.",
     "17:30", "Open Air Theatre", 120),
    ("Badminton Doubles Mixer", "Meet a new partner and play a round of friendly doubles. All skill levels welcome.",
     "08:00", "Indoor Sports Centre", 40),
    ("Mock Interview Workshop", "Practise an interview with a recent graduate and get feedback. Bring a copy of your CV.",
     "11:00", "Placement Centre", 48),
)


def staff_id(cur, role, email):
    cur.execute("""SELECT user_id FROM users WHERE role=%s AND active=1
                   AND (%s IS NULL OR email=%s) LIMIT 2 FOR UPDATE""", (role, email, email))
    users = cur.fetchall()
    if len(users) != 1:
        raise click.ClickException(f"Select one active {role} account with --{role} EMAIL.")
    return users[0]["user_id"]


@click.command("seed-demo-events")
@click.option("--admin", help="Active admin email if there is more than one.")
@click.option("--organizer", help="Active organizer email if there is more than one.")
@with_appcontext
def seed_demo_events(admin, organizer):
    """Add six upcoming demo events without replacing existing events."""
    added = 0
    with transaction(current_app.config["DB"]) as cur:
        admin_id = staff_id(cur, "admin", admin)
        organizer_id = staff_id(cur, "organizer", organizer)
        cur.execute("SELECT CURDATE() AS today")
        today = cur.fetchone()["today"]
        # Alternate creators, keeping each title with its original role on later runs.
        days = sorted(random.sample(range(2, 31), len(EVENTS)))
        for index, (title, description, start, location, capacity) in enumerate(EVENTS):
            cur.execute("SELECT event_id FROM events WHERE title=%s AND event_date>=%s LIMIT 1",
                        (title, today))
            if cur.fetchone():
                continue
            owner = organizer_id if index % 2 == 0 else None
            cur.execute(INSERT_EVENT, (title, description, today + timedelta(days=days[index]), start,
                                       location, capacity, "upcoming", owner, owner or admin_id))
            cur.execute("INSERT INTO event_schedule(event_id,demo_key) VALUES(%s,%s)",
                        (cur.lastrowid, f"seed-{index}"))
            added += 1
    click.echo(f"Added {added} demo events. Skipped {len(EVENTS) - added} existing dates.")
