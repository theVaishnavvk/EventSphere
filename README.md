# College Event Management System

A server-rendered Flask application for a college calendar, registration and attendance. The UI uses HTML, CSS and vanilla JavaScript. MySQL stores the accounts, events, assignments, registrations and attendance. Times use IST (UTC+05:30).

## Run the already migrated Windows workspace

The local environment file and database are ready in the original working folder. Keep .env and .private confidential. The release ZIP excludes them. Use PowerShell from the project folder.

~~~powershell
$python = ".\.venv-demo\Scripts\python.exe"
& $python -m flask --app app reset-password admin@college.com
& $python -m flask --app app run --host 127.0.0.1
~~~

Set a private password at the hidden prompt and confirm it. Visit http://127.0.0.1:5000/login and select Admin. Repeat the password command for organizer@college.com, john@student.com and priya@student.com if using those accounts. Choose separate passwords of 10 to 128 characters. The account emails in this section belong to the migrated copy only. The three archived events remain visible on the dashboard.

## Updating an existing four-table installation

The original local workspace has already been upgraded. On another installation, back up the database, stop Flask and run these commands from the updated project folder using your Flask environment.

~~~powershell
& $python -m pip install -r requirements.txt
& $python create_db.py --setup-user root
& $python -m flask --app app run --host 127.0.0.1
~~~

The initializer accepts the previous four-table schema and adds `student_profiles` with a primary key and foreign key on `users.user_id`. It can be run again. Existing names and unique sign-in emails stay in `users`. The new table stores optional stream, academic year, roll number, phone and a JPEG photo. Students without a profile can still register. A first save creates their profile row. Deleting an account cascades to its profile, while deactivation preserves it.

## Student profiles and coordination

Students can open **Profile** to change their own details. A valid name and email are required. Changing email requires the current password and ends other sessions. The app checks email format and uniqueness without sending verification mail. Academic year means year of study (1–8). Roll numbers are text up to 40 characters and may repeat across courses. One phone or WhatsApp number accepts 7–15 digits, an optional leading plus, spaces, parentheses and dashes. The app stores the digits and optional plus. It does not verify WhatsApp membership.

Choose a still JPEG, PNG or WebP image of up to 3 MB and 16 megapixels, or select **Remove photo when I save**, then save changes. Pillow re-encodes the photo without metadata at up to 512 pixels on its longest side. Photos are served through an authenticated route and never saved under static assets.

Admins can open any student name in **Accounts**. Staff can open student names in **Participants**. Organizers have read-only access to students registered for at least one event currently assigned to them, including past events. Access ends when the last qualifying assignment or registration is removed. Students cannot browse other students.

**Export CSV** on a roster and the admin **Student activity CSV** include the current name, stream, academic year, roll number, phone/WhatsApp and email. Missing values are blank. Photos are excluded. The event participation report contains totals only. Keep downloaded CSVs private. Import phone and roll number columns as text to preserve leading zeros. Values starting with spreadsheet formula characters, including international numbers starting with +, receive a protective apostrophe.

## Fresh Windows installation from the ZIP

1. Install 64-bit Python 3.12 with the Windows launcher, and MySQL Community Server 8.0.41 or a compatible MySQL 8 server with enforced CHECK constraints. Add MySQL's bin folder to PATH. Start MySQL80 in Windows Services. Install Chrome for browser testing.
2. Extract the ZIP into a new folder. Open PowerShell there. Use a fresh virtual environment so an older copy of Flask cannot shadow the pinned version.

~~~powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check
Copy-Item -LiteralPath .env.example -Destination .env
& $python -c "import secrets; print(secrets.token_hex(32))"
~~~

3. Put that random value in SECRET_KEY in .env. Use a new database name and a unique MySQL password for DB_PASSWORD. The commands below use the example DB_NAME and DB_USER. Quote values containing special characters in .env. Never reuse or share the original root password. Keep COOKIE_SECURE=0 for loopback HTTP. Set it to 1 for HTTPS.
4. In PowerShell, open the MySQL client with an administrator account. Replace the password marker below with the same strong DB_PASSWORD, preferably a generated alphanumeric value. Use a dedicated runtime account and a new schema. Escaping underscores in the grant prevents wildcard matches.

~~~powershell
mysql -u root -p
~~~

~~~sql
CREATE USER 'campus_app'@'localhost' IDENTIFIED BY 'REPLACE_WITH_GENERATED_DB_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON `college\_event\_v2`.* TO 'campus_app'@'localhost';
EXIT
~~~

5. Run the initializer with a MySQL setup account allowed to create the database and tables. It prompts for the setup password separately. Pick an administrator email you control. For a legacy import use the migration instructions below instead of creating the initial admin.

~~~powershell
& $python create_db.py --setup-user root --admin admin@yourcollege.edu
& $python -m flask --app app routes
& $python -m flask --app app run --host 127.0.0.1
~~~

6. Visit http://127.0.0.1:5000 and sign in using the Admin role. Open Accounts → Create account to add an organizer. A student can use Join as student. The initializer inserts no events or default passwords. It can be rerun with the same arguments. Existing users retain their passwords. Use the reset-password command to change a password locally. Stop Flask with Ctrl+C.

## Import the original three-table database

Skip these steps in the migrated workspace. Stop legacy writes during the copy. Back up first. Use a fresh destination in .env. The source must use the original users, events and registrations layout. Review source IDs, role assignments and dates first.

~~~powershell
mysqldump -u root -p --single-transaction --skip-add-drop-table --no-tablespaces --result-file=legacy-backup.sql college_event_db
& $python create_db.py --setup-user root
& $python migrate.py college_event_db --setup-user root
~~~

Keep the dump outside the project and restrict access. Compare IDs, row counts, titles, dates, owners and registered timestamps before switching users over. The importer reads the source, preserves global IDs and maps an organizer creator to the assigned organizer. Missing time and capacity are NULL on archived events. Unknown attendance is NULL. Creation timestamps for imported accounts reflect the import. Published sample addresses and unsupported old password formats receive unusable random passwords. Use reset-password for each affected account. The original database stays available.

Import stops on a nonempty destination, duplicate keys, invalid roles, missing required data or nonhistorical events that need scheduling information. The alternate six-table SQL sample has ambiguous role-local IDs. The importer refuses that layout until mappings have been independently reconciled. Never run the original setup script. If initialization fails partway through MySQL DDL, inspect the schema and use a new empty destination.

## Demonstration and permissions

Sign in as an organizer or admin and select **+ Add event** on Explore or Dashboard. Choose Upcoming and enter a future date, start time, location and capacity. Select **Create event** to open registration. Use **Edit event** and **Participants** on either page to manage the event. Admins can also open an event by title to delete it.

For a local demo, create at least one active admin and organizer, then run the following command from the project folder.

~~~powershell
& $python -m flask --app app seed-demo-events
~~~

If several accounts have the same role, specify the intended creator with `--admin EMAIL` or `--organizer EMAIL`. The command schedules six events on random dates 2 to 30 days ahead. Three belong to the organizer and three are managed by the administration. It skips any sample title already scheduled for today or later, including cancelled events. Run it again after dates pass to add new occurrences. It leaves earlier events and registrations intact.

Students can choose **Register** on Explore or under **Open for registration** in My Events, then select **Confirm registration**. My Events shows their registrations and up to three more events with available seats.

- Admin can create and deactivate accounts, assign an active organizer or leave an event unassigned, manage any event, remove registrations, download reports and permanently delete events. Sign-out and deactivation invalidate account sessions across devices. Account totals include inactive accounts.
- Organizers can create, edit, cancel, export and take attendance for their assigned events. Set status to Cancelled and save to preserve history. Attendance permits Present, Absent and Clear. Archived schedules cannot be edited.
- Students alone can register. The calendar includes future upcoming events and events marked ongoing today. Only upcoming events before the start time accept registration. My Events includes closed and archived registrations. Student cancellation is outside the selected policy.
- The registration transaction locks the event row before checking seats. Capacity edits use the same lock. The unique student/event pair rejects duplicates. Event deletion cascades to participants. Foreign keys restrict deletion of referenced users. Deactivation preserves registrations.
- To demonstrate the workflow, create a future event as organizer, register as student, check the roster and mark attendance as organizer, then export the CSV as admin. Use separate browser profiles or sign out when switching roles.

## Tests

The suite uses real MySQL on DB_HOST and DB_PORT. It creates unique college_event_test_* schemas and deletes only records created by the tests inside those schemas. It leaves the schemas for inspection. Use a dedicated test server or a MySQL account with schema creation and DML privileges limited to that prefix. For the connection-count check it must be able to see its own connections. Use the test credentials only in the current shell.

~~~powershell
& $python -m pip install -r requirements-dev.txt
$testLogin = Get-Credential -Message "MySQL test schema creator"
$env:TEST_DB_USER = $testLogin.UserName
$env:TEST_DB_PASSWORD = $testLogin.GetNetworkCredential().Password
try {
  & $python -m pytest -v -s tests
} finally {
  Remove-Item Env:TEST_DB_USER, Env:TEST_DB_PASSWORD
}
~~~

The Python Playwright package drives the installed Chrome browser in headless mode. No JavaScript build tools or frontend dependencies are required. Run the full suite for a fresh database per test module and per browser regression. See TEST_RESULTS.md for the measured run.

## Source layout

~~~text
app.py                 Flask factory, CSRF, error handling and password CLI
accounts.py            authentication, role checks and account management
profiles.py            student details, validated photos and access checks
events.py              calendar, dashboards, CRUD and seat reservations
demo.py                optional demo calendar command
participants.py        attendance, roster management and CSV reports
config.py / db.py      environment settings and transaction handling
create_db.py           repeatable setup and hashed account seeding
migrate.py             guarded legacy import into an empty database
database/schema.sql    canonical InnoDB schema
templates/             shared layout, forms, accounts, events and rosters
static/                local CSS, vanilla JS and campus illustration
tests/                 MySQL, browser, integrity and performance tests
requirements*.txt      pinned runtime and test dependencies
.env.example           configuration names without secrets
~~~

The Flask development server is for a local demonstration. Before exposing this app publicly, use a production WSGI server, HTTPS, login rate limiting, monitored backups and an institution-approved account recovery process.
# EventSphere
