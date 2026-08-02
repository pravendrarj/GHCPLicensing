# GitHub Copilot License Manager

A simple, secure web app to manage GitHub Copilot Business license assignments for a GitHub Enterprise.

## Architecture Overview

```mermaid
graph TB
    subgraph Browser
        UI[Web UI<br/>login.html / members.html]
    end

    subgraph Flask App
        FW[Flask Server<br/>localhost:5000]
        MW[Security Middleware<br/>CSRF · Rate Limit · CSP · Talisman]
        API[API Routes<br/>/api/members · /api/copilot/*]
        SESS[(Server-Side Session<br/>PAT stored in memory)]
    end

    subgraph GitHub
        GQL[GraphQL API<br/>Enterprise Members]
        REST[REST API<br/>Copilot Billing]
    end

    UI -->|HTTPS| FW
    FW --> MW
    MW --> API
    API --> SESS
    API -->|PAT Auth| GQL
    API -->|PAT Auth| REST
```

## User Flow

```mermaid
sequenceDiagram
    participant U as User
    participant App as Flask App
    participant GH as GitHub API

    U->>App: GET / (login page)
    App-->>U: Render login form + CSRF token

    U->>App: POST /connect (PAT + enterprise slug)
    App->>GH: Validate PAT (GraphQL)
    GH-->>App: Enterprise info
    App-->>U: 302 → /members

    U->>App: GET /members
    App-->>U: Members page (HTML shell)

    Note over U,App: JavaScript fetches data

    U->>App: GET /api/members
    App->>GH: GraphQL (paginated members)
    GH-->>App: Member list
    App-->>U: JSON members

    U->>App: GET /api/copilot/seats
    App->>GH: REST (billing/seats)
    GH-->>App: Seat assignments
    App-->>U: JSON seats

    U->>App: POST /api/copilot/assign
    App->>GH: PUT (add seats)
    GH-->>App: 200 OK
    App-->>U: Success

    U->>App: POST /api/copilot/remove
    App->>GH: DELETE (remove seats)
    GH-->>App: 200 OK
    App-->>U: Success
```

## Security Layers

```mermaid
graph LR
    REQ[Incoming Request] --> RL[Rate Limiter<br/>200/hr global<br/>10/min on /connect]
    RL --> CSRF[CSRF Validation<br/>Token required on POST]
    CSRF --> IV[Input Validation<br/>Regex + bounds check]
    IV --> AUTH[Session Auth<br/>login_required decorator]
    AUTH --> CSP[Response + CSP Headers<br/>Talisman]
    CSP --> CLIENT[Client]

    style RL fill:#fee,stroke:#c33
    style CSRF fill:#fef,stroke:#93c
    style IV fill:#eff,stroke:#39c
    style AUTH fill:#efe,stroke:#3c3
    style CSP fill:#ffe,stroke:#c93
```

## Features

- Authenticate with a GitHub PAT and Enterprise slug
- View all enterprise members with their Copilot license status
- Assign/remove Copilot Business licenses individually or in bulk
- Filter members by license status
- Search members by username

## API Routes

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/` | Login page |
| POST | `/connect` | Authenticate with PAT + slug |
| GET | `/members` | Members dashboard |
| GET | `/api/members` | Fetch enterprise members (JSON) |
| GET | `/api/copilot/seats` | Fetch Copilot seat assignments (JSON) |
| POST | `/api/copilot/assign` | Assign Copilot licenses |
| POST | `/api/copilot/remove` | Remove Copilot licenses |
| GET | `/logout` | Clear session and logout |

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
