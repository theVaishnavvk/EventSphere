# Campus Pulse, navigation and event alerts

## Scope

The existing Flask application already provided event management, registration, role checks, CSRF, a shared calendar, date locks, notifications and a calendar migration. This update builds on the in-progress navigation, Pulse and preview work in the workspace. It keeps the routes and database layout intact.

## What users see

- Explore shows Campus Pulse on the first unfiltered page. Searching, filtering or paging prioritizes the matching events. On smaller screens the four counts remain visible, and the activity lists expand on demand.
- Upcoming counts events with a future start and upcoming status. Today counts upcoming and ongoing events dated today. The seven-day window runs from today through six days ahead in IST. Counts can overlap.
- Total registrations counts existing participant rows for non-demo events across all dates and statuses. It is neither attendance nor a count of unique students. Removed registrations no longer contribute.
- Recently announced shows up to three open events ordered by descending event ID. The schema has no announcement timestamp, so this approximates creation order. Imports and distributed ID allocation can change the order. Event dates are labeled separately from registration times.
- Limited seats shows up to three bookable events with one to five places left or at most 20 percent capacity remaining, whichever threshold is larger. The display makes no claim about how quickly seats are selling.
- Recent activity shows up to four anonymous registrations ordered by timestamp, then ID. It fills remaining space with distinct event announcements. No participant name, identifier or contact information is included. Refresh the page for updated counts.
- The mobile menu can be opened by keyboard and closed with Escape. Reduced motion disables number transitions and decorative movement. The bell animates on an increase in unread count after the initial check.
- Event editors preview conflicts against existing times, rooms and assigned organizers. An unknown earlier end triggers a caution. The server rechecks conflicts under a transaction and date lock. Staff-only organizer data is omitted from guest and student calendar responses.
- The assigned organizer receives alerts when another staff member changes the schedule, title, location or status. Students and organizers receive 24-hour and 1-hour reminders through the authenticated inbox. Visible pages check every 90 seconds. Delivery while closed is not guaranteed.

## Data and release

Pulse uses aggregate queries and bounded lists. The calendar still fetches just the displayed month. This update requires no new columns, indexes, services or secrets. The existing calendar, status/date, event/student and inbox indexes remain in use. Total counts and the latest registration sort can still grow more expensive with large registration histories.

1. Rehearse on isolated staging with synthetic data. Check the production target privately against the deployment settings. Verify a backup and pause scheduling writes before an approved migration.
2. For the existing eight-table installation, run `python create_db.py --verify-only` with the restricted runtime identity. For a five-table installation, follow the [explicit upgrade](calendar.md#upgrade-an-existing-installation) with a separate setup identity using `python upgrade_calendar.py --setup-user USERNAME` or the [SQL Editor script](../database/upgrade_calendar.sql), then verify. Never run setup in Vercel startup or builds.
3. Check the current month via `/calendar?month=YYYY-MM`. Require `availability=true` and `issue=null` before relying on scheduling and alerts. In limited mode, saved events remain visible and Pulse uses original demo fingerprints. Altered examples may need manual designation. The previous production check reported missing planner tables.
4. After approval, deploy the reviewed revision using [the Vercel guide](vercel.md). Verify the homepage, mobile menu, calendar response, authenticated bell and dashboards. On unexpected errors pause scheduling and restore the previous application release, keeping the additive tables.

## Files

- Backend changes span `events.py`, `scheduling.py` and `notifications.py`.
- Templates under `templates/` include `base.html`, `events.html`, `event_form.html` and `event_details.html`.
- Assets under `public/static/` include `css/style.css`, `css/planner.css`, `js/script.js` and `js/planner.js`.
- Tests under `tests/` include `test_browser.py`, `test_controls.py`, `test_planner.py`, `test_planner_browser.py`, `test_enhancements.py` and `test_unit_workflows.py`. This guide is `docs/campus-pulse.md`.

## Manual verification

Interactive Flask requests against a disposable MySQL database confirmed that one registration for a six-seat Film Forum appeared in Pulse with five seats left and one unread organizer alert. A second booking in Studio 1 at 15:30 conflicted with 14:00–16:00. A 16:00 booking succeeded. Cancelling the first event produced a student cancellation notice.

Chrome screenshots were reviewed at desktop and phone sizes. Browser interactions were automated. Width checks at 320, 390, 768 and 1366 pixels found no horizontal overflow. A narrow-screen label wrapping issue was corrected and rechecked at 320 pixels. Local schema verification, JavaScript syntax checks and Python dependency checks passed.

## Automated verification

The final local run passed all 78 tests in 208.49 seconds on 24 December 2026 with Python 3.12.6, MySQL and Chrome. Run the suite using the [isolated test setup](../CONTRIBUTING.md#run-the-tests). The initial run exposed two test issues. The tablet workflow now opens the collapsed menu before following a dashboard link. The simulated database now treats a three-day-away event as outside both reminder windows.

Coverage includes all three roles, CSRF and input checks, public Pulse privacy, demo exclusion with both schema versions, staff-only calendar data, overlapping and simultaneous bookings, alert ownership, reminder timing and deduplication, rescheduling and cancellation, hidden tabs, keyboard control, reduced motion, profile editing, registration, attendance, CSV downloads, migration repeatability and deployment configuration.

With 1,000 events and 3,000 registrations the existing 25-page admin benchmark measured a 73.4 ms median and 91.8 ms maximum, with one database connection before and after. These measurements apply to local admin pages. Live TiDB and Vercel were untouched.
