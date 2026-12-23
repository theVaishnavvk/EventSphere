# Security and privacy

## Report an issue privately

Use **Security → Report a vulnerability** on the [GitHub repository](https://github.com/theVaishnavvk/EventSphere) if available. If that option is missing, ask the maintainer for a private contact channel without posting details of the issue.

Include the affected commit, role, impact and steps to reproduce with synthetic accounts. Omit passwords, cookies, tokens, photos, exports and real student information. Keep sensitive details out of public issues and pull requests.

## Protect local data

- Give each installation a unique `SECRET_KEY` and database password. Keep setup and test accounts separate from the app account. Never commit `.env`, credential files or database backups.
- If credentials are exposed, revoke or rotate them at the source and update the affected installations. Replacing the Flask signing key invalidates existing session cookies. Check repository history and shared copies for exposed data.
- Student profiles can include contact details, roll numbers and photos. Organizers can view students registered for their assigned events, including past events. Review assignments when responsibilities change.
- Roster and student activity CSVs contain personal data. Store exports privately, limit access and delete them when no longer required. Use a fresh demo database for screenshots.

## Before operating a public instance

Run behind HTTPS with `COOKIE_SECURE=1`, a production WSGI server and debug mode disabled. Add login rate limiting, review who can self-register and establish an account recovery process. The app checks email syntax but does not verify mailbox ownership. Plan backups, restores and retention before collecting student data.

An operator with trusted local access can reset an account after verifying the user's identity. From the configured virtual environment, run `python -m flask --app app reset-password user@example.org` with the account's email. Enter the password at the hidden prompt. The reset invalidates existing sessions for that account.
