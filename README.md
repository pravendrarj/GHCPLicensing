# GitHub Copilot License Manager

A simple, secure web app to manage GitHub Copilot Business license assignments for a GitHub Enterprise.

## Features

- Authenticate with a GitHub PAT and Enterprise slug
- View all enterprise members with their Copilot license status
- Assign/remove Copilot Business licenses individually or in bulk
- Filter members by license status
- Search members by username

## Security

- **CSRF protection** — all state-changing requests require a valid CSRF token (Flask-WTF)
- **Rate limiting** — 200 requests/hour globally, 10/minute on `/connect` (Flask-Limiter)
- **Content Security Policy** — strict CSP headers via Flask-Talisman (default-src 'self', allowlisted image sources for GitHub avatars)
- **Security headers** — HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy via Flask-Talisman
- **Input validation** — enterprise slug and usernames validated against strict regex; pagination bounded to 50 pages; bulk operations capped at 100 usernames
- **Session security** — PAT stored only in server-side session (never on disk); cookies are HttpOnly, SameSite=Lax, Secure in production
- **Secret key enforcement** — `FLASK_SECRET_KEY` env var required in production; random key generated for local dev only
- **Generic error messages** — API errors never leak internal details to the client
- Runs on localhost by default

## Required PAT Scopes

Your Personal Access Token needs these permissions:

- `manage_billing:copilot` — assign/remove Copilot seats
- `read:enterprise` — list enterprise members
- `read:org` — read organization membership
- 'copilot' as well

## Setup

```bash
cd ghcpLicense
pip install -r requirements.txt
```

### Dependencies

- `flask` — web framework
- `requests` — GitHub API calls
- `flask-wtf` — CSRF protection
- `flask-limiter` — rate limiting
- `flask-talisman` — security headers & CSP
- `flask-session` — server-side session storage

## Run

```bash
python app.py
```

Then open http://127.0.0.1:5000 in your browser.

## Production Notes

- Set `FLASK_ENV=production` to enforce HTTPS and secure cookies
- Set the `FLASK_SECRET_KEY` environment variable to a stable secret
- Deploy behind a reverse proxy with HTTPS (e.g., nginx)
- Consider restricting access to a VPN or internal network
