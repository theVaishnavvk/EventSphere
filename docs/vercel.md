# Deploy EventSphere through the Vercel dashboard

Vercel hosts Flask and serves static assets. You supply a reachable MySQL 8 server. The deployment never creates tables or imports local data. The steps below use a fresh, empty database and a separate setup account. They also work for a provider that assigns a database name such as `defaultdb`.

## 1. Prepare the database

1. Create a managed MySQL 8 database with InnoDB, enforced checks and foreign keys. Use a database name starting with a letter followed by letters, digits or underscores, up to 64 characters. Select a region near the Vercel function. Record the **DNS hostname** and TCP port. Use the hostname listed on the provider certificate, without a protocol, path or port.
2. Download the provider's **public CA certificate or trust bundle in PEM format** from its console. This app verifies the server certificate and hostname. It supports password authentication with server TLS. A provider requiring mutual TLS would also need client certificate support. Never upload a private key as a CA.
3. Create a runtime account with only `SELECT`, `INSERT`, `UPDATE` and `DELETE` on that database. Use a separate setup account with table creation, references and data privileges. Require encrypted connections on the provider side if available. Keep the setup account off Vercel.
4. Allow access from the machine running setup and from Vercel. If the provider requires fixed source IPs, configure [Vercel Static IPs](https://vercel.com/docs/networking/static-ips) on an eligible plan and allow the assigned outbound addresses. If project creation must come first, finish this network step before serving traffic. A database bound only to your computer or a private network without a route from Vercel will be unreachable.
5. Back up any existing database before applying schema changes. For an existing, compatible five-table EventSphere installation, skip initialization and use its admin account. Moving an existing local database to the provider requires a separate secure transfer. Keep dumps, student data and backups outside Git, the deployment and `public/`.

## 2. Configure and initialize from Windows

Use a fresh PowerShell session at the repository root and Python 3.12. If the project virtual environment already exists, skip its creation. These values override any local `.env` for this session only.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check

$env:DB_HOST = Read-Host "Provider DNS hostname"
$env:DB_PORT = Read-Host "Provider TCP port"
$env:DB_NAME = Read-Host "Provisioned database name"
$login = Get-Credential -Message "MySQL runtime account"
$env:DB_USER = $login.UserName
$env:DB_PASSWORD = $login.GetNetworkCredential().Password
$ca = (Resolve-Path -LiteralPath (Read-Host "Full path to the provider CA PEM")).Path
$env:DB_SSL_CA_B64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($ca))
$env:SECRET_KEY = & $python -c "import secrets; print(secrets.token_hex(32))"
$env:COOKIE_SECURE = "1"
```

For a **new, empty database already created by the provider**, run this once. The first prompt after the account names is for the MySQL **setup** password. The next two prompts set the EventSphere admin password. The admin email must be a valid email address. Stop if setup reports an error.

```powershell
$setup = Read-Host "MySQL setup username"
$admin = Read-Host "First EventSphere admin email"
& $python create_db.py --existing-database --setup-user $setup --admin $admin
```

This uses [database/schema.sql](../database/schema.sql) and skips `CREATE DATABASE`. If the database does not yet exist and your setup account may create it, omit `--existing-database`. Never place either initialization command in Vercel's build or start settings.

Check the runtime account over TLS. The first command should print a nonempty TLS version. The second should print `200` for the calendar.

```powershell
& $python -c "from config import settings; import mysql.connector as m; c=m.connect(**settings()['DB']); q=c.cursor(); q.execute('SHOW SESSION STATUS LIKE %s', ('Ssl_version',)); print(q.fetchone()); q.close(); c.close()"
& $python -c "from wsgi import app; print(app.test_client().get('/', base_url='https://localhost').status_code)"
```

## 3. Import the repository

1. Confirm that the [GitHub main branch](https://github.com/theVaishnavvk/EventSphere/tree/main) contains the deployment changes. Check for `wsgi.py`, `pyproject.toml`, `.python-version`, `vercel.json`, `.vercelignore`, the updated Python modules, templates and all three files under `public/static/`. Git import reads the pushed branch. Local edits alone are invisible to Vercel.
2. Open [Vercel New Project](https://vercel.com/new) or choose **Create New → Project** on the dashboard. Select your team, connect GitHub, grant access to **theVaishnavvk/EventSphere** and click **Import**. If it is already connected, open the existing project instead.
3. Use project name `eventsphere` if available. Select **Flask** as the framework preset, set **Root Directory** to the repository root (`./`) and leave the **Build Command**, **Output Directory** and **Install Command** overrides off. Use `main` as the production branch. There is no start command.
4. Expand **Environment Variables**. Use the table below. Scope production values to **Production** only. If the import form does not offer environment scopes, use a separate disposable demo configuration for the first deployment. Then set the production values under **Project → Environment Variables** and redeploy. Keep **Enable access to System Environment Variables** on.
5. Click **Deploy**. The first deployment targets production. Wait for **Ready** and confirm the selected Git commit. In an existing project, after changing variables, use **Deployments → ⋯ → Redeploy**, select the production deployment and confirm. Changes only apply to new deployments.

| Vercel key | Value | Type |
| --- | --- | --- |
| `SECRET_KEY` | The generated 64-character hex string. Keep it stable across deployments. | Secret |
| `DB_HOST` | Provider DNS hostname matching the certificate | Config |
| `DB_PORT` | Provider port as digits, commonly `3306` | Config |
| `DB_NAME` | Exact database name used during initialization | Config |
| `DB_USER` | Runtime username | Config |
| `DB_PASSWORD` | Runtime password, without surrounding quotes | Secret |
| `DB_SSL_CA_B64` | One-line Base64 of the public PEM bundle | Config |
| `COOKIE_SECURE` | `1` for HTTPS. Vercel deployments also force secure cookies. | Config |

To transfer the generated values without printing them, run `Set-Clipboard -Value $env:SECRET_KEY`, paste into the Secret field and save the value in a password manager. Then run `Set-Clipboard -Value $env:DB_SSL_CA_B64` and paste into its field. Clear the clipboard and close the PowerShell session when finished. Avoid clipboard history or syncing on a shared computer. Enter the database password from your password manager. Never paste a whole local `.env` or a MySQL URL.

For Preview deployments, use a different signing key, test database, account and corresponding CA. Do not grant pull requests access to real student records.

## 4. Verify the deployment

- Open the HTTPS URL. Check `/`, `/login` and `/about`, then open `/static/css/style.css`, `/static/js/script.js` and `/static/campus.svg`. CSS, JavaScript and SVG should be returned directly. No public URL should include `/public`.
- Sign in as admin. On a disposable deployment, use [the demo workflow](../README.md#try-the-workflow) to test event creation, registration, attendance and CSV download. Sign out and confirm a protected page redirects to sign-in.
- If deployment fails, check the build logs for the selected Python version, dependency installation and entry point. A startup error naming an environment variable means its value or target environment needs attention. For a 503, inspect the function logs and check hostname, port, access rules, credentials, CA and schema. Never disable certificate verification to troubleshoot.
- The app keeps its 3 MiB photo limit. Large CSV exports may exceed [Vercel's response limit](https://vercel.com/docs/functions/limitations). Check real-world export sizes with synthetic data, database connection limits and [security precautions](../SECURITY.md) before using real records.

## How the deployment works

[Flask on Vercel](https://vercel.com/docs/frameworks/backend/flask) runs `wsgi:app` as one WSGI function. The factory registers the same routes and CLI commands locally. `public/static/` maps to `/static/` on the CDN and in Flask. Only public assets belong there. Student photos stay in MySQL behind authenticated routes.

The [Python runtime](https://vercel.com/docs/functions/runtimes/python) uses Python 3.12. The runtime dependencies in `pyproject.toml` mirror `requirements.txt`. Run `python -m pytest -q tests/test_deployment.py` after changing them. The MySQL driver receives a temporary CA file and enables [certificate and identity verification](https://dev.mysql.com/doc/connector-python/en/connector-python-connectargs.html). Only local loopback connections outside Vercel may omit the CA.

See [Vercel project creation](https://vercel.com/docs/projects/managing-projects), [environment variable settings](https://vercel.com/docs/environment-variables/managing-environment-variables) and [redeployment](https://vercel.com/docs/deployments/managing-deployments).
