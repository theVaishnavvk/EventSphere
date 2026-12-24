# Deploy EventSphere on Vercel with TiDB Cloud Starter

## 1. Prepare the database and network

For an existing installation, complete the [calendar upgrade](calendar.md#upgrade-an-existing-installation) before releasing the new code. Use the first step below for a fresh installation.

1. Follow the [TiDB Cloud Starter setup guide](tidb.md) through runtime verification. Keep that PowerShell session open. Your database must pass both the schema check and a calendar request before deploying.
2. Use separate SQL accounts for the installer and the application. Only the restricted runtime account belongs in Vercel. Never configure schema setup, migration, demo seeding or password reset as a build command.
3. Ensure Vercel can reach the provider's public endpoint through the firewall. Where fixed IP rules are required, configure an approved solution such as [Vercel Static IPs](https://vercel.com/docs/networking/static-ips) and allow the assigned outbound addresses. If project creation must come first, complete the network setup before serving traffic.
4. Keep local MySQL for development. Remote native MySQL connections also require TLS, the actual provider port and a public CA. All setup commands assume an existing remote database. The local [MySQL instructions](../README.md#local-setup) still support creating a database on loopback.

## 2. Import the repository after approval

Only publish a reviewed revision with owner approval. An existing Git integration can deploy automatically when its branch changes. Verify previews are isolated before publishing.

1. Confirm that the [GitHub main branch](https://github.com/theVaishnavvk/EventSphere/tree/main) contains the deployment changes. Check for `wsgi.py`, `pyproject.toml`, `.python-version`, `vercel.json`, `.vercelignore`, the updated Python modules, templates and all assets under `public/static/`. Git import reads the pushed branch. Local edits alone are invisible to Vercel.
2. Open [Vercel New Project](https://vercel.com/new) or choose **Create New → Project** on the dashboard. Select your team, connect GitHub, grant access to **theVaishnavvk/EventSphere** and click **Import**. If it is already connected, open the existing project instead.
3. Use project name `eventsphere` if available. Select **Flask** as the framework preset, set **Root Directory** to the repository root (`./`) and leave the **Build Command**, **Output Directory** and **Install Command** overrides off. Use `main` as the production branch. There is no start command.
4. Expand **Environment Variables**. Use the table below. Scope production values to **Production** only. If the import form does not offer environment scopes, use a separate disposable demo configuration for the first deployment. Then set the production values under **Project → Environment Variables** and redeploy. Keep **Enable access to System Environment Variables** on.
5. Click **Deploy**. The first deployment targets production. Wait for **Ready** and confirm the selected Git commit. In an existing project, after changing variables, use **Deployments → ⋯ → Redeploy**, select the production deployment and confirm. Changes only apply to new deployments.

| Vercel key | Value | Type |
| --- | --- | --- |
| `SECRET_KEY` | The generated 64-character hex string. Keep it stable across deployments. | Secret |
| `DB_HOST` | DNS hostname from Connect matching the certificate | Config |
| `DB_PORT` | SQL port from Connect, normally `4000` for Starter | Config |
| `DB_NAME` | Exact database name used during initialization | Config |
| `DB_USER` | Full prefixed runtime SQL username from Connect | Config |
| `DB_PASSWORD` | Runtime password, without surrounding quotes | Secret |
| `DB_SSL_CA_B64` | One-line Base64 of the public PEM bundle | Config |
| `COOKIE_SECURE` | `1` for HTTPS. Vercel deployments also force secure cookies. | Config |

To transfer the generated values without printing them, run `Set-Clipboard -Value $env:SECRET_KEY`, paste into the Secret field and save the value in a password manager. Then run `Set-Clipboard -Value $env:DB_SSL_CA_B64` and paste into its field. Clear the clipboard and close the PowerShell session when finished. Avoid clipboard history or syncing on a shared computer. Enter the database password from your password manager. Never paste a whole local `.env` or a MySQL URL.

For Preview deployments, use a different signing key, test database, account and corresponding CA. Do not grant pull requests access to real student records.

## 3. Verify the deployment

- Open the HTTPS URL. Check `/`, `/login` and `/about`, then open `/static/css/style.css`, `/static/css/planner.css`, `/static/js/script.js`, `/static/js/planner.js` and `/static/campus.svg`. CSS, JavaScript and SVG should be returned directly. No public URL should include `/public`.
- Sign in as admin. On a disposable deployment, use [the demo workflow](../README.md#try-the-workflow) to test event creation, registration, attendance and CSV download. Sign out and confirm a protected page redirects to sign-in.
- If deployment fails, check the build logs for the selected Python version, dependency installation and entry point. A startup error naming an environment variable means its value or target environment needs attention. For a 503, inspect the function logs and check hostname, port, access rules, credentials, CA and schema. Never disable certificate verification to troubleshoot.
- The app keeps its 3 MiB photo limit. Large CSV exports may exceed [Vercel's response limit](https://vercel.com/docs/functions/limitations). Check real-world export sizes with synthetic data, database connection limits and [security precautions](../SECURITY.md) before using real records.

## How the deployment works

[Flask on Vercel](https://vercel.com/docs/frameworks/backend/flask) runs `wsgi:app` as one WSGI function. The factory registers the same routes and CLI commands locally. `public/static/` maps to `/static/` on the CDN and in Flask. Only public assets belong there. Student photos stay in MySQL behind authenticated routes.

The [Python runtime](https://vercel.com/docs/functions/runtimes/python) uses Python 3.12. The runtime dependencies in `pyproject.toml` mirror `requirements.txt`. Run `python -m pytest -q tests/test_deployment.py` after changing them. The MySQL driver receives a temporary CA file and enables [certificate and identity verification](https://dev.mysql.com/doc/connector-python/en/connector-python-connectargs.html). Only local loopback connections outside Vercel may omit the CA.

See [Vercel project creation](https://vercel.com/docs/projects/managing-projects), [environment variable settings](https://vercel.com/docs/environment-variables/managing-environment-variables) and [redeployment](https://vercel.com/docs/deployments/managing-deployments).
