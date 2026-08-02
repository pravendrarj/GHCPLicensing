import os
import re
import secrets
from functools import wraps

from flask import Flask, render_template, request, session, redirect, url_for, jsonify
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
import requests

app = Flask(__name__)

# Secret key: require env var in production, fallback for dev only
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    if os.environ.get("FLASK_ENV") == "production":
        raise RuntimeError("FLASK_SECRET_KEY must be set in production")
    app.secret_key = secrets.token_hex(32)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("FLASK_ENV") == "production"
app.config["WTF_CSRF_TIME_LIMIT"] = 3600

# CSRF protection
csrf = CSRFProtect(app)

# Rate limiting
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per hour"],
    storage_uri="memory://",
)

# Security headers (CSP, HSTS, X-Frame-Options, etc.)
csp = {
    'default-src': "'self'",
    'img-src': ["'self'", "https://avatars.githubusercontent.com"],
    'script-src': ["'self'", "'unsafe-inline'"],
    'style-src': ["'self'", "'unsafe-inline'"],
}
Talisman(
    app,
    force_https=os.environ.get("FLASK_ENV") == "production",
    content_security_policy=csp,
    session_cookie_secure=os.environ.get("FLASK_ENV") == "production",
)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_GRAPHQL = "https://api.github.com/graphql"

MAX_PAGINATION_PAGES = 50
ENTERPRISE_SLUG_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?$")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "pat" not in session or "enterprise" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def gh_headers():
    return {
        "Authorization": f"Bearer {session['pat']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def graphql_query(pat, query, variables=None):
    headers = {
        "Authorization": f"Bearer {pat}",
        "Content-Type": "application/json",
    }
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    resp = requests.post(GITHUB_GRAPHQL, headers=headers, json=payload, timeout=30)
    return resp


def validate_enterprise_slug(slug):
    """Validate enterprise slug matches GitHub naming rules."""
    return bool(ENTERPRISE_SLUG_RE.match(slug))


def validate_usernames(usernames):
    """Validate a list of usernames. Returns (valid, error_message)."""
    if not isinstance(usernames, list):
        return False, "Usernames must be a list."
    if len(usernames) == 0:
        return False, "No usernames provided."
    if len(usernames) > 100:
        return False, "Cannot process more than 100 usernames at once."
    for name in usernames:
        if not isinstance(name, str) or not USERNAME_RE.match(name):
            return False, f"Invalid username format: {name[:40]}"
    return True, None


@app.route("/")
def login():
    if "pat" in session:
        return redirect(url_for("members"))
    return render_template("login.html")


@app.route("/connect", methods=["POST"])
@limiter.limit("10 per minute")
def connect():
    pat = request.form.get("pat", "").strip()
    enterprise = request.form.get("enterprise", "").strip()

    if not pat or not enterprise:
        return render_template("login.html", error="PAT and Enterprise slug are required.")

    if not validate_enterprise_slug(enterprise):
        return render_template("login.html", error="Invalid enterprise slug format.")

    # Validate PAT by checking authenticated user
    headers = {
        "Authorization": f"Bearer {pat}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    resp = requests.get(f"{GITHUB_API_BASE}/user", headers=headers, timeout=10)
    if resp.status_code != 200:
        return render_template("login.html", error="Invalid PAT. Authentication failed.")

    # Validate enterprise access via GraphQL
    query = """
    query($slug: String!) {
      enterprise(slug: $slug) {
        name
        slug
      }
    }
    """
    resp = graphql_query(pat, query, {"slug": enterprise})
    if resp.status_code != 200:
        return render_template("login.html", error="Unable to verify enterprise access. Please try again.")

    data = resp.json()
    if data.get("errors"):
        return render_template("login.html", error="Cannot access the specified enterprise. Check your permissions.")

    if not data.get("data", {}).get("enterprise"):
        return render_template("login.html", error="Enterprise not found. Check the slug.")

    session["pat"] = pat
    session["enterprise"] = enterprise
    return redirect(url_for("members"))


@app.route("/members")
@login_required
def members():
    return render_template("members.html", enterprise=session["enterprise"])


@app.route("/api/members")
@login_required
def api_members():
    enterprise = session["enterprise"]
    pat = session["pat"]
    members_list = []
    cursor = None
    page_count = 0

    while page_count < MAX_PAGINATION_PAGES:
        query = """
        query($slug: String!, $first: Int!, $after: String) {
          enterprise(slug: $slug) {
            members(first: $first, after: $after) {
              nodes {
                ... on EnterpriseUserAccount {
                  login
                  avatarUrl
                  name
                }
                ... on User {
                  login
                  avatarUrl
                  name
                }
              }
              pageInfo {
                hasNextPage
                endCursor
              }
            }
          }
        }
        """
        variables = {"slug": enterprise, "first": 100, "after": cursor}
        resp = graphql_query(pat, query, variables)

        if resp.status_code != 200:
            return jsonify({"error": "Failed to fetch members."}), 500

        data = resp.json()
        if data.get("errors"):
            return jsonify({"error": "Failed to fetch members."}), 500

        enterprise_data = data.get("data", {}).get("enterprise")
        if not enterprise_data:
            return jsonify({"error": "Enterprise not found"}), 404

        members_data = enterprise_data.get("members", {})
        nodes = members_data.get("nodes", [])

        for node in nodes:
            if node and node.get("login"):
                members_list.append({
                    "login": node["login"],
                    "avatar_url": node.get("avatarUrl", ""),
                    "name": node.get("name", ""),
                })

        page_info = members_data.get("pageInfo", {})
        if page_info.get("hasNextPage"):
            cursor = page_info["endCursor"]
            page_count += 1
        else:
            break

    return jsonify({"members": members_list})


@app.route("/api/copilot/seats")
@login_required
def api_copilot_seats():
    enterprise = session["enterprise"]
    pat = session["pat"]
    assigned_logins = set()
    cursor = None

    while True:
        query = """
        query($slug: String!, $first: Int!, $after: String) {
          enterprise(slug: $slug) {
            members(first: $first, after: $after) {
              nodes {
                ... on EnterpriseUserAccount {
                  login
                  enterpriseUserAccount: user {
                    login
                  }
                }
                ... on User {
                  login
                }
              }
              pageInfo {
                hasNextPage
                endCursor
              }
            }
          }
        }
        """
        # Try REST API for copilot seats (this endpoint may work even if members REST doesn't)
        break

    # Try REST API for copilot billing seats
    resp = requests.get(
        f"{GITHUB_API_BASE}/enterprises/{enterprise}/copilot/billing/seats",
        headers=gh_headers(),
        params={"per_page": 100},
        timeout=30,
    )
    if resp.status_code == 200:
        data = resp.json()
        seats = data.get("seats", [])
        for seat in seats:
            assignee = seat.get("assignee")
            if assignee:
                assigned_logins.add(assignee.get("login", ""))
        # Handle pagination with bounds
        total = data.get("total_seats", 0)
        page = 2
        while len(assigned_logins) < total and page <= MAX_PAGINATION_PAGES:
            resp = requests.get(
                f"{GITHUB_API_BASE}/enterprises/{enterprise}/copilot/billing/seats",
                headers=gh_headers(),
                params={"per_page": 100, "page": page},
                timeout=30,
            )
            if resp.status_code != 200:
                break
            seats = resp.json().get("seats", [])
            if not seats:
                break
            for seat in seats:
                assignee = seat.get("assignee")
                if assignee:
                    assigned_logins.add(assignee.get("login", ""))
            page += 1
    elif resp.status_code == 404:
        # Try org-level endpoint — get orgs in the enterprise first
        pass

    return jsonify({"assigned_logins": list(assigned_logins)})


@app.route("/api/copilot/assign", methods=["POST"])
@login_required
def api_copilot_assign():
    enterprise = session["enterprise"]
    data = request.get_json()
    if not data:
        return jsonify({"error": "Invalid request body."}), 400
    usernames = data.get("usernames", [])

    valid, error = validate_usernames(usernames)
    if not valid:
        return jsonify({"error": error}), 400

    resp = requests.post(
        f"{GITHUB_API_BASE}/enterprises/{enterprise}/copilot/billing/selected_users",
        headers=gh_headers(),
        json={"selected_usernames": usernames},
        timeout=30,
    )

    if resp.status_code in (200, 201):
        return jsonify({"success": True, "message": f"Assigned {len(usernames)} user(s).", "details": resp.json()})
    else:
        return jsonify({"error": "License assignment failed. Check permissions and try again."}), resp.status_code


@app.route("/api/copilot/remove", methods=["POST"])
@login_required
def api_copilot_remove():
    enterprise = session["enterprise"]
    data = request.get_json()
    if not data:
        return jsonify({"error": "Invalid request body."}), 400
    usernames = data.get("usernames", [])

    valid, error = validate_usernames(usernames)
    if not valid:
        return jsonify({"error": error}), 400

    resp = requests.delete(
        f"{GITHUB_API_BASE}/enterprises/{enterprise}/copilot/billing/selected_users",
        headers=gh_headers(),
        json={"selected_usernames": usernames},
        timeout=30,
    )

    if resp.status_code in (200, 204):
        result = resp.json() if resp.content else {}
        return jsonify({"success": True, "message": f"Removed {len(usernames)} user(s).", "details": result})
    else:
        return jsonify({"error": "License removal failed. Check permissions and try again."}), resp.status_code


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5000)
