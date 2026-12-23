# EventSphere

EventSphere helps a college run an event from the first announcement to the attendance report. Students can find an event and reserve a seat. Organizers can see who registered, take attendance and download a roster.

![Guest view of the campus calendar with search, date sorting and seats remaining for demo events](docs/screenshots/calendar.png)

[Mobile preview](docs/screenshots/calendar-mobile.png) · [Local setup](#local-setup) · [Deploy on Vercel](docs/vercel.md) · [Try the workflow](#try-the-workflow) · [Testing and contributions](CONTRIBUTING.md)

## What each role can do

| Role | Workflow |
| --- | --- |
| Visitor | Search by title or location, filter by status, sort by date and view event details. |
| Student | Join, register for an upcoming event, see registrations and attendance in **My Events**, and update a profile and photo. |
| Organizer | Create events, manage assigned events, view registrants, mark or clear attendance and export rosters as CSV. |
| Admin | Manage accounts and assignments, manage all events, remove registrations and download event and student reports. |

All times use **India Standard Time (UTC+05:30)**. Registration closes at the start time or when seats run out. The app locks the event row while checking capacity, and MySQL enforces one registration per student per event.

## Stack

Python and Flask render Jinja templates. MySQL stores events, registrations, accounts and profiles. Pillow processes profile photos. Flask and Vercel serve the files in `public/static/` at `/static/`. There is no frontend build step.

For a fresh hosted deployment, start with the [TiDB Cloud Starter guide](docs/tidb.md), then follow the [Vercel dashboard guide](docs/vercel.md). See the [compatibility and test report](docs/migration-report.md) for the local results and pending cloud checks. The setup script requires enforced checks and foreign keys. Use `python create_db.py --verify-only` to inspect a configured database without writing data.

## Local setup

These instructions use Windows PowerShell, Python 3.12 with the `py` launcher, Git and a running MySQL 8 server with the `mysql` client on PATH. The tested server version is 8.0.41. Use a fresh database for this walkthrough. Chrome is only needed for the browser tests.

### 1. Install the dependencies

```powershell
git clone https://github.com/theVaishnavvk/EventSphere.git
Set-Location EventSphere
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check
```

If you already have a checkout, start at the virtual environment step in the project root. Run the remaining commands in the same PowerShell session.

### 2. Configure the app

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& $python -c "import secrets; print(secrets.token_hex(32))"
```

Edit your local `.env`. Put the generated value in `SECRET_KEY` and use a different, unique password for `DB_PASSWORD`. Keep both private. Existing environment variables take precedence over the file.

| Setting | Local value or requirement |
| --- | --- |
| `SECRET_KEY` | Random Flask session signing key, at least 32 characters. |
| `DB_HOST`, `DB_PORT` | `127.0.0.1`, `3306` for the local server. |
| `DB_NAME` | `eventsphere` for the SQL below. |
| `DB_USER`, `DB_PASSWORD` | `eventsphere_app` and its MySQL password. |
| `DB_SSL_CA_B64` | Leave blank for local MySQL. Remote connections require the provider's Base64-encoded PEM CA bundle. |
| `COOKIE_SECURE` | `0` for local HTTP. Use `1` when serving over HTTPS. |

### 3. Prepare MySQL

Open the MySQL client with a setup account that can create users, databases and tables and grant privileges.

```powershell
mysql -u root -p
```

In the MySQL prompt, replace the password marker with the same password you set for `DB_PASSWORD`. The app account needs only data access to this database.

```sql
CREATE USER 'eventsphere_app'@'localhost' IDENTIFIED BY '<your-generated-database-password>';
GRANT SELECT, INSERT, UPDATE, DELETE ON eventsphere.* TO 'eventsphere_app'@'localhost';
EXIT
```

Back in PowerShell, replace the example email with your own. The initializer prompts separately for the MySQL setup password and a new **EventSphere admin** password of 10–128 characters. It creates the database and five tables from [the schema](database/schema.sql).

```powershell
& $python create_db.py --setup-user root --admin admin@example.org
```

### 4. Start the app

```powershell
& $python -m flask --app app run --host 127.0.0.1
```

Open [the calendar](http://127.0.0.1:5000/) or [sign in](http://127.0.0.1:5000/login) with the **Admin** role. The interface is labeled **Campus Events**. A fresh calendar starts empty. Stop the development server with Ctrl+C.

## Try the workflow

1. As admin, open **Accounts → Create account** and add an organizer.
2. Sign in as the organizer. Select **+ Add event**, choose **Upcoming**, enter a future date and time, a location and a capacity, then select **Create event**.
3. Sign out and choose **Join as student**. Sign in as the student, find the event under **Explore**, select **Register** and confirm. Check **My Events**.
4. Return as the organizer. Open **Participants**, mark the student present and select **Export CSV**. Keep roster downloads private.

To populate a local demo instead of entering events by hand, create one active admin and one active organizer, then run this command with the server stopped.

```powershell
& $python -m flask --app app seed-demo-events
```

The command schedules up to six sample events 2–30 days ahead. It skips titles already scheduled for today or later. If several staff accounts share a role, use `--admin EMAIL` or `--organizer EMAIL` to select one.

## Development

The Flask factory and CLI live in [app.py](app.py). The main workflows are in [accounts.py](accounts.py), [events.py](events.py), [participants.py](participants.py) and [profiles.py](profiles.py). See [CONTRIBUTING.md](CONTRIBUTING.md) for database and browser tests.

This setup runs the Flask development server on loopback. Read [SECURITY.md](SECURITY.md) before handling student data or planning a deployment. No license has been selected for this repository.
