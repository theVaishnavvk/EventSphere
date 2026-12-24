# EventSphere

[Live demo](https://eventsphere-gamma-six.vercel.app/) · [Local setup](#local-setup) · [Try the workflow](#try-the-workflow) · [Testing](#testing) · [Deployment](#deployment)

EventSphere is a college event management system. Students reserve seats through a public campus calendar. Organizers manage their events and take attendance. Administrators manage accounts, assign organizers and download participation reports.

## Explore the calendar

Open **Monthly schedule** on Explore or your dashboard. Select a date to see times, venues and links. Students can spot their registrations. Organizers and admins can check availability in the event editor. Fictional examples remain available on Explore and do not reserve campus dates.

Sign in to use the notification bell. In-app reminders are checked while the site is active. See the [calendar guide and test results](docs/calendar.md) for timing, scheduling rules and the **required upgrade for existing installations**.

Visitors can search by title or location, filter by status and sort by date. **Explore** shows upcoming events and today's ongoing events by default. Choose **Completed** or **Cancelled** to find those listings. All dates and times use India Standard Time (UTC+05:30).

The **Sample events** section includes examples across all four statuses. Students can reserve the remaining seats at the hackathon, theatre auditions and printing workshop. The first confirmed registration saves the event and its date to the calendar under the first active administrator. The event then appears in the regular list. Initial sample counts are illustrative. Only actual online registrations appear in rosters and reports. The admin capacity field controls the online allocation. The [theatre auditions example](https://eventsphere-gamma-six.vercel.app/sample_events/theatre-auditions) also shows applicants awaiting review, who do not occupy confirmed seats.

## Accounts and registration

| Role | What you can do |
| --- | --- |
| Student | Join through **Join as student**, edit your profile and photo, register for events, and check registrations and attendance in **My Events**. |
| Organizer | Create events, edit or cancel events assigned to you, mark or clear attendance, and export participant rosters as CSV. |
| Admin | Create accounts, change account status, assign organizers, manage all events, remove registrations, and export event participation and student activity reports. |

Only students can sign up publicly. Students can register for **Upcoming** events scheduled for today or later and **Ongoing** events today while seats remain. Registration stays open after the start time and closes when the event is marked completed or cancelled, or its calendar date passes in IST. Selecting **Confirm registration** reserves a seat immediately. The app locks the event row while checking capacity, and a unique database constraint prevents duplicate registrations.

## Technology

Python 3.12 and Flask render Jinja templates. The frontend uses HTML, CSS and vanilla JavaScript with no build step. Pillow processes student profile photos. The app connects to MySQL through Connector/Python.

The [schema](database/schema.sql) has eight tables. `users` stores accounts, `student_profiles` and `organizer_profiles` hold role-specific details, and `participants` links students to `events` and records attendance. The calendar adds `event_schedule`, `schedule_days` and `notifications`.

## Local setup

Use Windows PowerShell, Python 3.12 with the `py` launcher, Git and a running MySQL 8 server with enforced foreign keys and `CHECK` constraints. Make sure the `mysql` client is on your PATH. These steps assume a fresh local database.

### 1. Install dependencies

If you already have the repository, open its root directory and skip the first two commands. Use the same PowerShell session for the remaining steps.

```powershell
git clone https://github.com/theVaishnavvk/EventSphere.git
Set-Location EventSphere
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check
```

### 2. Configure the application

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
& $python -c "import secrets; print(secrets.token_hex(32))"
```

In `.env`, set `SECRET_KEY` to the generated value and choose a separate password for `DB_PASSWORD`. Keep both private. Existing environment variables take precedence over `.env`.

For this walkthrough, use the [example configuration](.env.example) defaults of `127.0.0.1:3306`, database `eventsphere` and user `eventsphere_app`. Leave `DB_SSL_CA_B64` empty for local MySQL and keep `COOKIE_SECURE=0` for local HTTP.

### 3. Create the MySQL application account

Use a MySQL administrator for setup. The application rejects `root` as its runtime user.

```powershell
mysql -u root -p
```

At the MySQL prompt, replace the password marker with the value you chose for `DB_PASSWORD`.

```sql
CREATE USER 'eventsphere_app'@'localhost' IDENTIFIED BY '<your-database-password>';
GRANT SELECT, INSERT, UPDATE, DELETE ON eventsphere.* TO 'eventsphere_app'@'localhost';
EXIT
```

### 4. Initialize and verify the database

Back in PowerShell, replace `admin@example.org` with your email. Enter the MySQL setup password when prompted, then choose and confirm a separate EventSphere admin password of 10–128 characters.

```powershell
& $python create_db.py --setup-user root --admin admin@example.org
& $python create_db.py --verify-only
```

The first command creates the database, tables and initial admin. Rerunning it preserves existing accounts. The second checks the schema with the application account without writing data.

### 5. Start Flask

```powershell
& $python -m flask --app app run --host 127.0.0.1
```

Open the [local calendar](http://127.0.0.1:5000/). Choose **Sign in**, select **Admin** and enter the email and EventSphere password from step 4. Press Ctrl+C in PowerShell to stop the server.

## Try the workflow

1. As admin, open **Accounts → Create account** and select **Organizer**. Create the account, then sign out.
2. Sign in as the organizer. Choose **+ Add event**, set **Upcoming**, enter a title, future date, start and end times, location and capacity, then select **Create event**.
3. Sign out, select **Join as student** and create a student account. Sign in as **Student** and find the new event under **Explore**. Choose **Register → Confirm registration** and check **My Events**.
4. Sign back in as the organizer. Open **Participants**, mark the student **Present** and select **Export CSV**. Keep downloaded rosters private.

### Optional local demo data

To practice registration with more events, run the following command against your local database after creating an active organizer. If Flask is still running, press Ctrl+C first and restart it afterwards.

```powershell
& $python -m flask --app app seed-demo-events
```

This writes up to six upcoming events to MySQL, scheduled 2–30 days ahead. It skips titles already scheduled for today or later. If you have multiple active admins or organizers, specify `--admin EMAIL` or `--organizer EMAIL` to select the accounts.

## Testing

Install the development dependencies and run the deployment configuration checks without a database connection.

```powershell
& $python -m pip install -r requirements-dev.txt
& $python -m pytest -q tests/test_deployment.py
```

For integration and browser tests, follow the [test setup](CONTRIBUTING.md#run-the-tests). The full suite uses a disposable local MySQL server, separate test credentials and Playwright with Google Chrome. It leaves the generated test databases in place.

## Deployment

The Vercel entry point is [`wsgi:app`](wsgi.py). For a hosted setup, follow the [TiDB Cloud Starter guide](docs/tidb.md) and then the [Vercel guide](docs/vercel.md). Remote database connections require a Base64-encoded public CA bundle in `DB_SSL_CA_B64`. Initialize the database separately before deployment and review the [security guidance](SECURITY.md) before handling student data.
