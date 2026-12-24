# Compact calendar and reminders

## Using the planner

Open **Monthly schedule** on Explore or a dashboard. On small screens, expand it first. Use the previous and next buttons to change months, or choose **Today's events** to return to today. Arrow keys move focus between dates. Enter or Space selects a date. A dot means one event and a number means several. The list shows time, venue, status and a link to the event. Students see a separate marker and **Registered** label for their own bookings.

**Next up** shows a student’s next registration or an organizer’s next assigned event with a countdown. Times use IST (UTC+05:30). Fictional events remain bookable through Explore and can appear in personal schedules. They never occupy real calendar slots. An installation containing only demo and archived records has no marked dates.

On **Add event** or **Edit event**, select a day to set the form date and preview other events. A busy day can still have available rooms and times. Up to three nearby empty dates in the displayed month are suggested, starting from today or later. The preview is advisory. The server rechecks the booking when you save.

### Scheduling rules

- New active bookings and changes to the booking slot, venue or organizer require an end time later on the same day. Back-to-back bookings are allowed. Overnight bookings are unsupported.
- Upcoming and ongoing real events block overlapping times for the same venue or the same assigned organizer. Venue matching ignores case and extra whitespace. Different spellings or aliases for one room still need consistent naming by staff.
- Completed events remain visible for reference. Cancelled, archived and fictional events are omitted. None of these block a booking.
- Existing events retain their original start times. An unknown end appears as **End unknown**. Only the known start can be protected until an organizer supplies the end. Review these bookings before relying on availability.
- Creation and edits lock the destination date in `schedule_days` before checking overlaps and saving in the same transaction. This works even on an empty date. The application uses READ COMMITTED and pessimistic transactions on TiDB. Direct SQL writers and older application releases bypass these rules.

### Notifications and privacy

Open the bell to view up to 12 notices, unread first. Use **View event**, **Mark as read** or **Mark all as read**. The badge counts all visible unread notices. Escape closes the panel.

| Recipient | Notices |
| --- | --- |
| Student | New bookable campus events, registration confirmations, registered event changes, cancellations and reminders |
| Organizer | Registrations and reminders for assigned events, conflicts encountered during scheduling |
| Admin | Event creation and changes, registrations and scheduling conflicts |

Authenticated pages check the inbox when active and poll every 90 seconds while visible. A hidden tab pauses polling. The next check generates due reminders in batches of up to 20 events per user. Each event has a 24-hour and a 1-hour reminder window. If the first check is in the last hour, only the more urgent reminder is generated. Records include the event, start time, venue and link. Rescheduling, cancellation, reassignment and removal of a registration invalidate affected reminders.

**Delivery while the site is closed is not guaranteed.** There is no background worker, push service or email delivery. An event can start before the user next opens the site.

`GET /calendar?month=YYYY-MM` queries only the specified month and adds the viewer's own registration flag. It returns no roster or student contact information. `POST /notifications` requires a signed-in session and the existing CSRF token. Inbox queries and read actions are scoped to the account and role. SQL parameters carry user values. Existing roster and CSV authorization still applies.

## Upgrade an existing installation

Fresh databases use the [standard setup](../README.md#local-setup). Existing installations need an explicit migration before the new application serves traffic. No new environment variables are required.

| Added table | Purpose |
| --- | --- |
| `event_schedule` | Event ID, optional end time and fictional event marker |
| `schedule_days` | One persistent date key per day touched by scheduling writes. An entry alone never indicates a booking. |
| `notifications` | Recipient, role, related event, message, timestamps and unique per-user deduplication key |

1. Rehearse on a separate staging database with synthetic records. For TiDB, review the [integrity, account and TLS instructions](tidb.md) through step 4. Use the existing database name and restricted runtime credentials. Keep the installation's signing key stable. Verify the intended host, database and TLS identity check. Keep the separate setup account off Vercel.
2. Obtain approval before touching live TiDB. Verify a restorable backup, pause writes and record the account, event and registration totals. Identify any edited fictional examples by ID. Run the following from the project root in the configured PowerShell session using the Python environment from setup.

~~~powershell
$setup = Read-Host "Separate setup SQL username"
& $python upgrade_calendar.py --setup-user $setup
if ($LASTEXITCODE -ne 0) { throw "Review migration output before proceeding" }
& $python create_db.py --verify-only
~~~

3. The upgrade verifies existing tables and creates missing additions. It preserves the original records. DDL may commit one table at a time. On failure, inspect the database before rerunning. The script can resume with compatible existing tables. The final verification uses the restricted runtime identity and must report **Schema verified**.
4. Compare the original totals. Review the following query against known fictional examples. The migration matches the original seed's title, description, time, location and capacity or a saved sample marker. For edited examples that no longer match, rerun the upgrade with one `--demo-id NUMBER` per confirmed fictional ID, then verify again. Review unexpected matches with the database owner before release.

~~~sql
SELECT e.event_id, e.title, e.event_date, s.demo_key, s.end_time
FROM events e LEFT JOIN event_schedule s USING (event_id)
WHERE s.demo_key IS NOT NULL
   OR (e.status IN ('upcoming', 'ongoing') AND s.end_time IS NULL)
ORDER BY e.event_date, e.event_id;
~~~

### TiDB Cloud SQL Editor option

Use [upgrade_calendar.sql](../database/upgrade_calendar.sql) if the setup identity is only available in the SQL Editor. This is an alternative to the Python upgrade for a known compatible EventSphere schema. The Python command also verifies the existing table definitions before making changes.

1. Complete the backup and staging checks above. Confirm the selected cluster and database match the deployed Production settings. Use the setup account. Run this read-only check first.

~~~sql
SELECT DATABASE() AS selected_database;
SHOW TABLES;
SELECT COUNT(*) AS accounts FROM users;
SELECT COUNT(*) AS events_kept FROM events;
SELECT COUNT(*) AS registrations FROM participants;
~~~

2. Confirm the original tables include `users`, `student_profiles`, `organizer_profiles`, `events` and `participants`. Stop if the installation or record totals are unexpected. Run the entire SQL file in that database. It creates only missing planner tables and inserts recognized fictional event markers. It does not grant permissions, create accounts or replace events.
3. Check for errors, `expected_tables_present = 8` and unchanged record counts. Review demo markers as above. Verify with the restricted runtime identity and check the live calendar response below. The SQL file is excluded from the Vercel runtime.

## Checking the production database

Before release, verify the configured database using the **runtime** account. The SQL Editor can show eight tables for the setup account even if the deployed app connects to a different database or lacks access. Compare the selected cluster and database with the Production settings in Vercel. Keep these values private.

~~~sql
SELECT DATABASE();
SELECT s.event_id, s.end_time, s.demo_key, d.schedule_date,
       n.notification_id, n.audience, n.dedupe_key, n.read_at
FROM event_schedule s, schedule_days d, notifications n WHERE 1=0;
~~~

The second query should succeed with zero rows. Verify the app account has SELECT, INSERT, UPDATE and DELETE for this database only. Keep the setup identity separate.

Request `/calendar?month=YYYY-MM` with the current month. Check that `availability` is true and `issue` is null. An HTTP 200 alone does not verify the full installation.

| Issue | Action |
| --- | --- |
| `migration` | Check for missing tables on the exact cluster and database used by production. Follow the upgrade instructions for that installation. |
| `access` | Have the database owner review the restricted runtime account's grants on the three added tables. |
| `schema` | Run the read-only verifier and review any incompatible column definitions with the owner. |

If the planner tables are missing or inaccessible, the app can still read the original five tables. Saved event registration, attendance, reports and month browsing continue. Original demo fixtures and known sample markers are filtered using their saved details. Edited fictional examples may be indistinguishable until metadata access returns. Staff scheduling, sample creation, notifications and availability suggestions pause. No confirmation notices are backfilled for registrations made during this interval. The next request checks access again. Reload after repair and test a booking in staging. Unrelated database errors still fail normally.

## Safe release

Run the [local suite](../CONTRIBUTING.md#run-the-tests) against disposable local MySQL only. In a separate approved TiDB staging installation, repeat the booking race with two organizers, registration, reminder, permission and CSV checks. Confirm only one overlapping reservation succeeds. Verify the Preview environment uses isolated credentials and synthetic data.

Get approval before pushing to main or triggering production deployment. An integrated branch can deploy automatically. Follow the [Vercel guide](vercel.md) with `wsgi:app`, existing TLS settings and the restricted runtime identity. Keep migration and seeding commands out of builds, startup and requests. Avoid serving writes from old and new versions together.

After release check the home page, both planner assets, one month response, dashboards and bell. If verification fails, pause scheduling writes, restore the prior application revision and leave the additive tables intact. Reconcile any writes made through older code before re-enabling the planner.

## Verification on 24 December 2026

**66 passed in 117.68 seconds** on Python 3.12.6, pytest 9.2.0, local MySQL 8.0.41 and headless Chrome. This includes five planner integration tests and one new browser test. Dependency and JavaScript syntax checks passed.

| Automated coverage | Result |
| --- | --- |
| Upgrade | Repeated the five-to-eight-table upgrade twice on a disposable database. Original event data, unknown end and demo marker verified. |
| Calendar | Month boundaries, invalid months, multiple events, free dates, student and guest visibility, demo exclusion and legacy starts passed. |
| Booking | Two organizers submitted the same slot concurrently. Exactly one event was stored. Venue normalization, organizer overlap, different rooms, adjacent slots, invalid times, edits and cancellation passed. |
| Inbox | Role isolation, access denial, unread counts, individual and bulk reads, registration, updates, cancellations, organizer transfers and roster removals passed. |
| Reminders | Two concurrent checks for events starting in 59, 1,439 and 1,442 minutes produced two due reminders total. Repeated checks preserved read state. |
| Chrome | Navigation, today, keyboard focus, registration markers, details, countdown, bell, date suggestions and responsive layouts passed. No polls occurred during 180 simulated hidden seconds. One poll resumed on visibility. |
| Existing features | Authentication, dashboards, profile photos, student registration, attendance, participant management and CSV tests passed. |
| Load and deployment | Local run with 1,000 events and 3,000 registrations measured 61.9 ms median and 74.2 ms maximum over 25 admin page requests. Local WSGI, static assets, TLS configuration and simulated TiDB checks passed. |

### Manual regression

Used interactive Flask client requests against isolated synthetic data and visually inspected Chrome screenshots. Browser clicks were automated. Desktop and mobile screenshots showed a selected date with two events and one registration, a mobile availability preview with three alternatives, and a mobile inbox with two unread notices and one read notice.

1. Booked Film club at 14:30–16:00 IST on 26 December in Media Room. A 15:30 booking for the same room was rejected. A 16:00 booking succeeded.
2. Registered a student. December returned both events and marked only Film club as joined. January returned none. Checked My Events, Next up, confirmation, organizer alert and CSV export.
3. Moved Film club to West Hall within the next hour. One reminder and an update appeared. Marking all as read and refreshing kept the unread count at zero. Cancellation removed the reminder and freed the calendar slot.
4. Verified the student received HTTP 403 for the roster while the admin received HTTP 200.
5. Verified the local installation kept 6 accounts, 9 events and 6 registrations after upgrade. Six seed events were tagged. Schema verification passed. The running local homepage, About page, December calendar response, planner CSS and JavaScript returned HTTP 200.

Local timing does not predict cloud latency. The initial deployment of `64cb790` built successfully but returned HTTP 503 for the homepage and monthly schedule. The operator reported eight tables in the SQL Editor. Verification of the application account is a separate check.

### Production recovery regression

**Final suite with the SQL Editor migration included — 71 passed in 120.71 seconds.** The SQL script ran twice in the same disposable five-table installation. The verifier confirmed eight tables, two unchanged event records, one registration and one fictional marker. The final 25-page check measured a 58.9 ms median and 70.7 ms maximum with stable connections.

**70 passed in 123.06 seconds** on 24 December 2026. The four added cases passed alongside the original browser, database and application tests. The 25-page performance check recorded a 60.9 ms median and 117.3 ms maximum with one connection before and after. JavaScript syntax and Python dependency checks passed.

The follow-up suite exercises the original five tables and checks recovery after upgrade in the same running app. It covers a missing table, simulated read denial, a missing column and an unrelated connection failure.

During manual testing in an isolated MySQL database, a 14:00–16:00 Studio 1 booking blocked an overlapping 15:00 request. Temporarily renaming the schedule table reproduced missing metadata. Explore and the monthly endpoint returned 200, a student reserved a seat, and the registration appeared in My Events. Scheduling and inbox requests returned 503. Restoring the table brought back the 16:00 end time, inbox and registration marker on reload. A simultaneous Studio 2 booking succeeded. Cancelling Studio 1 produced a cancellation notice and left Studio 2 visible.

### Live read-only checks

After deployment of `398dadf`, the homepage, current month endpoint, About, login, sample details, planner stylesheet and script returned HTTP 200. Chrome at 1366 and 390 pixels verified month navigation, return to today, event details and page width. Manual screenshot review confirmed desktop sidebar and expanded phone layouts. December 2026 returned zero real events. January 2027 returned the saved 6 January event and only public calendar fields. The first live check reported `issue=migration` and `availability=false`, indicating a missing planner table on the deployed connection. No production writes were made by these checks.

## Files in this change

| Area | Added | Updated |
| --- | --- | --- |
| Application | `scheduling.py`, `notifications.py` | `app.py`, `db.py`, `events.py`, `demo.py`, `participants.py`, `.vercelignore` |
| Database | `upgrade_calendar.py`, `database/upgrade_calendar.sql` | `.gitignore`, `create_db.py`, `database/schema.sql`, `database/verify.py` |
| Interface | `templates/planner.html`, `public/static/css/planner.css`, `public/static/js/planner.js` | `templates/base.html`, `templates/events.html`, `templates/event_form.html`, `templates/event_details.html` |
| Tests | `tests/test_planner.py`, `tests/test_planner_browser.py` | `tests/conftest.py`, `tests/test_browser.py`, `tests/test_demo.py`, `tests/test_deployment.py`, `tests/test_system.py` |
| Guides | `docs/calendar.md` | `README.md`, `docs/tidb.md`, `docs/vercel.md` |
