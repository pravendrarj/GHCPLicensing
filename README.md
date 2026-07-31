# GitHub Copilot License Manager

A simple, secure web app to manage GitHub Copilot Business license assignments for a GitHub Enterprise.

## Features

- Authenticate with a GitHub PAT and Enterprise slug
- View all enterprise members with their Copilot license status
- Assign/remove Copilot Business licenses individually or in bulk
- Filter members by license status
- Search members by username

## Security

- PAT is stored only in a server-side session (never on disk)
- Session cookies are HttpOnly and SameSite=Lax
- No credentials are logged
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

## Run

```bash
python app.py
```

Then open http://127.0.0.1:5000 in your browser.

## Production Notes

- Set the `FLASK_SECRET_KEY` environment variable to a stable secret
- Deploy behind a reverse proxy with HTTPS (e.g., nginx)
- Consider restricting access to a VPN or internal network
