"""Explicit additive upgrade for an existing installation. Never run at app startup."""
import argparse
from getpass import getpass

from config import settings
from create_db import initialize
from db import transaction
from demo import EVENTS
from events import SAMPLES, saved_sample_slug


def tag_examples(options, extra_ids=()):
    with transaction(options) as cur:
        # Match the complete original seed fingerprint, never a title alone.
        for index, (title, description, start, location, capacity) in enumerate(EVENTS):
            cur.execute("""INSERT INTO event_schedule(event_id,demo_key)
                SELECT e.event_id,%s FROM events e LEFT JOIN event_schedule s USING(event_id)
                WHERE s.event_id IS NULL AND e.title=%s AND e.description=%s
                AND e.event_time=%s AND e.location=%s AND e.max_participants=%s""",
                        (f"seed-{index}", title, description, start, location, capacity))
        for sample in SAMPLES.values():
            cur.execute("""SELECT e.event_id,e.title,e.description,e.location
                           FROM events e LEFT JOIN event_schedule s USING(event_id)
                           WHERE s.event_id IS NULL AND e.title=%s AND e.location=%s""",
                        (sample["title"], sample["location"]))
            for row in cur.fetchall():
                slug = saved_sample_slug(row)
                if slug:
                    cur.execute("INSERT INTO event_schedule(event_id,demo_key) VALUES(%s,%s)",
                                (row["event_id"], slug))
        for eid in extra_ids:
            cur.execute("""INSERT INTO event_schedule(event_id,demo_key) VALUES(%s,'legacy-demo')
                           ON DUPLICATE KEY UPDATE demo_key=COALESCE(demo_key,'legacy-demo')""", (eid,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup-user", required=True)
    parser.add_argument("--demo-id", type=int, action="append", default=[],
                        help="Reviewed ID of a previously edited fictional event (repeatable)")
    args = parser.parse_args()
    options = settings()["DB"]
    if not args.setup_user.strip() or args.setup_user == options["user"]:
        parser.error("Use a separate setup account.")
    options.update(user=args.setup_user, password=getpass("Database setup password: "))
    initialize(options, existing_database=True, calendar_upgrade=True)
    if args.demo_id:
        tag_examples(options, args.demo_id)
    print("Calendar upgrade verified. Review the demo designations before release.")
