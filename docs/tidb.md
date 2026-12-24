# EventSphere on TiDB Cloud Starter

For an existing EventSphere database, follow the [calendar upgrade](calendar.md#upgrade-an-existing-installation).

Use this guide for a **fresh MySQL-compatible Starter instance**. The app can still use [native MySQL locally](../README.md#local-setup). Nothing in the app creates remote resources on startup. These are operator instructions for a future, approved setup. Keep the existing database and its backups separate.

## 1. Choose the target

1. Sign in to [TiDB Cloud](https://tidbcloud.com/). After the owner approves provisioning, choose **Starter**, **MySQL compatibility**, and a region near the planned Vercel function. Wait for the instance to become available.
2. Select the instance, open **Connect**, and use the [public endpoint](https://docs.pingcap.com/tidbcloud/connect-via-standard-connection-serverless/). Copy its exact DNS hostname, SQL port (usually 4000) and prefixed setup username into a password manager. Keep the setup password there too. Use the complete username including the dot and instance prefix.
3. Permit your setup computer's outbound IP in the endpoint firewall. For deployment, plan Vercel outbound access separately. Use an approved egress path such as [Vercel Static IPs](https://vercel.com/docs/networking/static-ips) where available. Do not open the database to every address just to resolve a connection error.
4. Follow [PingCAP's TLS instructions](https://docs.pingcap.com/tidbcloud/secure-connections-to-serverless-clusters/). Download the current public root CA in PEM format from the official source linked there. Save it outside the checkout. The file should contain a BEGIN CERTIFICATE block. Never use a private key, a client certificate or an endpoint URL as the CA.

## 2. Verify integrity support before creating any tables

Open the instance's SQL Editor with the setup account. Run this read-only query.

~~~sql
SELECT VERSION(), @@GLOBAL.tidb_enable_check_constraint,
       @@GLOBAL.tidb_enable_foreign_key, @@SESSION.foreign_key_checks,
       @@SESSION.tidb_constraint_check_in_place_pessimistic;
~~~

All four settings must be ON or 1. TiDB documents [CHECK enforcement](https://docs.pingcap.com/tidbcloud/constraints/) as disabled by default. The [system variable](https://docs.pingcap.com/tidbcloud/system-variables/?plan=starter) controlling it has global scope. If it is off, stop and ask the instance owner to confirm that this tier allows enabling it. With separate approval for the cluster-wide change, an authorized operator can use the following SQL where supported.

~~~sql
SET GLOBAL tidb_enable_check_constraint = ON;
~~~

Reconnect and repeat the read-only checks. If the setting is locked, missing, or another required flag is off, stop and consult PingCAP support. Use a compatible configuration or native MySQL until all checks pass. EventSphere never changes global settings, bypasses constraints or silently retries without TLS.

## 3. Create a dedicated database and runtime identity

Only proceed after approval. Confirm the selected instance is the intended fresh target. Execute the following once in SQL Editor. If the database exists, stop and inspect it first.

~~~sql
CREATE DATABASE eventsphere CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
SHOW FULL TABLES FROM eventsphere;
~~~

The result should be empty. Use the SQL user manager under **Settings → SQL Users** or have the database owner provision a dedicated login. Follow [Manage Database Users](https://docs.pingcap.com/tidbcloud/configure-sql-users/). Give the runtime user only SELECT, INSERT, UPDATE and DELETE on eventsphere. Avoid any inherited all-database roles. If the console cannot scope privileges narrowly, have the owner use SQL grants. For an existing newly created login, replace the marker below with its exact prefixed name and match the host part to the created user.

~~~sql
GRANT SELECT, INSERT, UPDATE, DELETE ON eventsphere.* TO '<full-prefixed-runtime-user>'@'%';
SHOW GRANTS FOR '<full-prefixed-runtime-user>'@'%';
~~~

Inspect all grants and roles. A narrow grant cannot override a broader one. Keep the separate setup identity with schema creation, references and data privileges off Vercel. The EventSphere administrator created later is an application login, separate from both SQL accounts.

## 4. Configure a temporary PowerShell session

Use a new Windows PowerShell session in the project root with Python 3.12. Leave the local .env unchanged. This shell's variables override it. Use your runtime SQL identity at the credential prompt. Do not put secrets in commands or chat.

~~~powershell
py -3.12 -m venv .venv-cloud
$python = ".\.venv-cloud\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check

$env:DB_HOST = Read-Host "DNS hostname from Connect"
$env:DB_PORT = Read-Host "SQL port from Connect"
$env:DB_NAME = "eventsphere"
$login = Get-Credential -Message "Complete prefixed runtime SQL username and password"
$env:DB_USER = $login.UserName
$env:DB_PASSWORD = $login.GetNetworkCredential().Password
$ca = (Resolve-Path -LiteralPath (Read-Host "Full path to the public CA PEM")).Path
$env:DB_SSL_CA_B64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($ca))
$env:SECRET_KEY = & $python -c "import secrets; print(secrets.token_hex(32))"
$env:COOKIE_SECURE = "1"
& $python -c "from config import settings; d=settings()['DB']; print(d['host'], d['port'], d['database'], d['ssl_verify_identity'])"
~~~

The last command validates configuration locally. Check the destination and that the final value is True. Save the new signing key securely for this installation. Keep the same key across redeployments. For native local development, use the separate defaults in [.env.example](../.env.example). Keep COOKIE_SECURE=0 for loopback HTTP only.

## 5. Initialize after explicit approval

Check the host and database again. Run from your setup workstation. Never run setup in a Vercel build, import, application request or startup hook.

~~~powershell
$setup = Read-Host "Complete prefixed setup SQL username"
$admin = Read-Host "First EventSphere admin email"
& $python create_db.py --existing-database --setup-user $setup --admin $admin
~~~

Enter the setup SQL password when prompted, then a distinct 10–128 character application password twice. The installer checks integrity settings before DDL, creates eight tables using [schema.sql](../database/schema.sql), verifies keys and checks, then inserts a hashed admin password. Repeating with the same admin email preserves that account. Existing incompatible or partial remote schemas are refused. DDL can commit table by table. After an interruption, inspect the partial result with the owner before attempting a repair. Never rerun an old destructive initializer.

## 6. Verify with the restricted account

Use the same shell. The first command reads schema metadata only. The second loads the real WSGI application and reads the public calendar using a verified connection.

~~~powershell
& $python create_db.py --verify-only
& $python -c "from wsgi import app; r=app.test_client().get('/',base_url='https://localhost'); print(r.status_code); raise SystemExit(r.status_code != 200)"
~~~

Expect “Schema verified” and HTTP 200. Stop on errors. Check the endpoint, firewall, prefixed username, CA, permissions, integrity settings and the exact schema version. Do not suppress verification failures. The local automated suite refuses remote targets.

Before production, use an explicitly approved, isolated cloud staging database and synthetic records. Confirm all roles, profile photo upload and removal, CSV downloads, duplicate email and enrollment rejection, concurrent last-seat registration and delete cascades there. Use two student sessions for the final seat and check that exactly one registration is stored. Verify invalid capacity and academic year writes fail at the database layer. Keep production data out of staging.

Continue with the [Vercel deployment guide](vercel.md). After transferring the settings securely, clear the clipboard if used and close this PowerShell session.
