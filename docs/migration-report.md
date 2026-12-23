# EventSphere deployment preparation

23 December 2026 · Local changes only

## Inventory and cleanup

The starting Git checkout at b1a28a1 already used generic MySQL settings, a temporary PEM trust file and a Vercel WSGI entry point. The repository scan found no Railway JSON or TOML files, proxy endpoints, internal hostnames, deployment commands, SSH tunnel instructions, connection URLs, provider-specific dependencies or obsolete local environment keys to remove. **No Railway files or settings were deleted.** The active local .env was left intact. Remote consoles, remote environment values, accounts, services, databases and SSH keys were outside the audit. No deployment, push, commit or data transfer was performed.

The tracked SQL schema and initializer remain the setup source. The ignored, local legacy importer and old reports are unrelated to a fresh installation. Keep private backups outside source packages. Earlier source backups contain sensitive configuration. Review and rotate old credentials independently before operating publicly.

## Implementation and compatibility

| Area | Change or existing behavior |
| --- | --- |
| Driver and TLS | Retained mysql-connector-python, certificate validation, hostname checking, temporary PEM storage and HTTPS-only Vercel cookies. Remote hosts require a public CA. Port selection uses 4000 for TiDB Cloud DNS endpoints when unset and 3306 otherwise. Explicit ports take precedence. |
| Identity | The exact Starter prefix is preserved. The runtime configuration rejects bare root and prefixed root names. Privileges must still be verified with SHOW GRANTS. Setup credentials are entered separately. Local dotenv interpolation is disabled to preserve literal password characters. |
| Collation | Fresh tables and connector sessions use utf8mb4_unicode_ci, a [supported collation](https://docs.pingcap.com/tidbcloud/character-set-and-collation/). Existing MySQL users tables using utf8mb4_0900_as_ci remain valid and are never converted. The new collation folds accents and may change ordering of names. The app accepts normalized ASCII email addresses and retains a case-insensitive unique key. Account search explicitly lowercases names with a binary comparison to keep accented and unaccented spellings distinct. |
| Schema integrity | Preserved five primary keys, three AUTO_INCREMENT columns, ENUM values, eight checks, six foreign keys, two non-primary unique keys and cascade/restrict rules. IDs are database-assigned and need not be contiguous. Only verified local four-table installations may add the profile table. Missing, partial or incompatible remote schemas cannot be repaired automatically. |
| TiDB settings | The installer and TiDB request path require check enforcement, foreign key support, session foreign key checks and immediate pessimistic uniqueness checks. Missing or disabled settings stop the operation. No global settings are changed by the code. See [TiDB constraints](https://docs.pingcap.com/tidbcloud/constraints/) and [foreign keys](https://docs.pingcap.com/tidbcloud/foreign-key/). |
| Transactions | Native MySQL keeps READ COMMITTED. Detection uses the server version or TiDB Cloud hostname. TiDB sessions explicitly begin [pessimistic transactions](https://docs.pingcap.com/tidb/stable/pessimistic-transaction/) because [READ COMMITTED depends on this mode](https://docs.pingcap.com/tidbcloud/transaction-isolation-levels/). Event mutations acquire the same event-row lock before counting seats. Organizer validation now uses FOR UPDATE. |
| Reports and times | Explicit GROUP BY columns avoid reliance on functional-dependency inference. Existing strict SQL modes and IST (+05:30) remain required. The initializer checks the session and case-insensitive comparisons. |
| Profiles | The profile upsert uses bound values without MySQL row-alias syntax. The private MEDIUMBLOB, authenticated photo route, image validation, 3 MiB upload cap, metadata stripping and 512-pixel JPEG thumbnail remain in place. |
| Hosting | Reviewed Python 3.12 version files, matching dependency pins, wsgi:app, vercel.json, .vercelignore, public/static and Jinja templates. No hosting file or frontend change was necessary. The [Vercel Flask entry point](https://vercel.com/docs/frameworks/backend/flask) opens no database at import time. |

## Files changed

| Action | Files |
| --- | --- |
| Modified configuration | .env.example, .gitignore, config.py |
| Modified database and application | create_db.py, database/schema.sql, db.py, accounts.py, events.py, participants.py, profiles.py |
| Modified tests | tests/conftest.py, tests/test_deployment.py |
| Modified documentation | README.md, CONTRIBUTING.md, docs/vercel.md |
| Added | database/verify.py, tests/test_database_setup.py, docs/tidb.md, docs/migration-report.md |

## Verification

**The final local run had 57 passes, 0 failures and 0 skips in 83.62 seconds.** The dashboard benchmark used 1,000 events and 3,000 registrations. Over 25 pages the median was 51.5 ms and the maximum 63.7 ms. The connection count returned to its baseline.

Local execution used Windows, Python 3.12.6, Connector/Python 26.10.0, MySQL 8.0.41 and Chrome. New test schemas were randomly named on loopback and populated only with synthetic records. The tests leave these schemas available for inspection. The existing local application database was inspected in read-only mode. The initial full run was interrupted when PowerShell treated expected argparse error output as a shell error. The test now captures and checks those messages.

| Result | Scope |
| --- | --- |
| PASS | Local dependency consistency, WSGI import without connecting, 25 Flask URL rules, Vercel configuration, template rendering, static files and cookie settings. |
| PASS | Invalid and missing settings, full prefixed database username, port defaults, untrusted CA rejection and strict TLS options. A separate real local Connector/Python connection using an unrelated CA failed certificate validation as expected. |
| PASS | Read-only verification of an empty target with no writes, preservation of the old four-table MySQL collation during profile-table upgrade, fresh and repeated setup, hashed administrator creation, detection of an unrelated table, modified CHECK, missing uniqueness, wrong delete action and incompatible photo type. |
| PASS | All three roles, permissions, event creation, edits, ownership, cancellation and deletion, duplicate and concurrent registration, attendance, CSV reports, profile and photo changes, rollback, pagination, performance and Chrome regression workflows. |
| PASS | Driver simulations for disabled TiDB settings, transaction startup, commit, rollback and closure. These tests do not exercise a TiDB server. |
| PENDING | Live Starter account privileges, global variable availability, CA chain, actual SQL parsing, schema metadata, enforcement, concurrency, cascades and profile storage on TiDB. No remote access or authorization was provided. |
| PENDING | Real Vercel build, deployment, egress routing, HTTPS cookies and production-size response limits. No publication was authorized. |

## Next actions

Use the [TiDB setup guide](tidb.md) and [Vercel instructions](vercel.md) after explicit approval. Verify the instance allows enforced checks before creating tables. If a required variable is locked off, or a server reports an unexpected schema definition, stop and review the configuration. Do not bypass validation. Keep production secrets out of Git, chat and previews. Run a separate, approved staging workflow before introducing real student data.
