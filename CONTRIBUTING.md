# Contributing to EventSphere

For a bug report, include the affected role, what you tried, what you expected and what happened. Use fictional data. Follow [the private reporting guidance](SECURITY.md) for security issues.

## Run the tests

Follow the [local setup](README.md#local-setup) through the environment configuration. Install Google Chrome. The browser tests use Playwright with the installed Chrome channel.

Use a **disposable local MySQL server**. The integration fixture refuses non-loopback hosts and Vercel environments. Close any shell used for TiDB setup first. The suite reads `DB_HOST` and `DB_PORT` from the normal configuration and switches to the credentials below. Verify that those settings point to your test server before continuing. The normal configuration still needs a valid `SECRET_KEY`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`.

The test account needs permission to create schemas and tables, define foreign keys and read and write test rows. Restrict it to schemas beginning with `college_event_test_`. Tests create random schema names and leave those schemas on the server. Dispose of the test instance afterwards.

From the project root, in a new PowerShell session, run

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-dev.txt
& $python -m pip check
$testLogin = Get-Credential -Message "MySQL test account"
try {
    $env:TEST_DB_USER = $testLogin.UserName
    $env:TEST_DB_PASSWORD = $testLogin.GetNetworkCredential().Password
    & $python -m pytest -q tests
} finally {
    Remove-Item Env:TEST_DB_USER, Env:TEST_DB_PASSWORD -ErrorAction SilentlyContinue
    Remove-Variable testLogin
}
```

TiDB-specific driver checks simulate provider responses locally. Cloud validation is a separate step in [the setup guide](docs/tidb.md). The suite covers schema drift, role permissions, concurrent registrations, profiles and photos, CSV exports, database constraints, the demo calendar, pagination and browser workflows. For a quick check of the public assets, run `node --check public/static/js/script.js` if Node.js is installed.

Keep runtime pins in `pyproject.toml` and `requirements.txt` synchronized. Run `& $python -m pytest -q tests/test_deployment.py` to check the [Vercel configuration](docs/vercel.md), TLS settings and WSGI entry point without a live database.

## Send a change

1. Work on a branch and keep one change per pull request. Add a regression test for a bug fix.
2. Run the relevant tests. Include the commands, results and any skipped checks in the pull request.
3. Inspect `git status --short` and `git diff --cached`. Exclude credentials, dumps, private reports, student records and identifying screenshots.
4. Describe the user-visible behavior and any changes to schema or configuration. Use demo data for screenshots.
