import os
import secrets
from functools import wraps

from flask import Flask, render_template, request, session, redirect, url_for, jsonify
import requests

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

GITHUB_API_BASE = "https://api.github.com"
GITHUB_GRAPHQL = "https://api.github.com/graphql"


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


@app.route("/")
def login():
    if "pat" in session:
        return redirect(url_for("members"))
    return render_template("login.html")


@app.route("/connect", methods=["POST"])
def connect():
    pat = request.form.get("pat", "").strip()
    enterprise = request.form.get("enterprise", "").strip()

    if not pat or not enterprise:
        return render_template("login.html", error="PAT and Enterprise slug are required.")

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
        return render_template("login.html", error=f"GraphQL error: {resp.status_code} - {resp.text[:200]}")

    data = resp.json()
    if data.get("errors"):
        error_msg = data["errors"][0].get("message", "Unknown error")
        return render_template("login.html", error=f"Cannot access enterprise: {error_msg}")

    if not data.get("data", {}).get("enterprise"):
        return render_template("login.html", error=f"Enterprise '{enterprise}' not found. Check the slug.")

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

    while True:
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
            return jsonify({"error": f"GraphQL error: {resp.status_code}"}), 500

        data = resp.json()
        if data.get("errors"):
            return jsonify({"error": data["errors"][0].get("message", "Unknown error")}), 500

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
        # Handle pagination
        total = data.get("total_seats", 0)
        page = 2
        while len(assigned_logins) < total:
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
    usernames = data.get("usernames", [])

    if not usernames:
        return jsonify({"error": "No usernames provided."}), 400

    resp = requests.post(
        f"{GITHUB_API_BASE}/enterprises/{enterprise}/copilot/billing/selected_users",
        headers=gh_headers(),
        json={"selected_usernames": usernames},
        timeout=30,
    )

    if resp.status_code in (200, 201):
        return jsonify({"success": True, "message": f"Assigned {len(usernames)} user(s).", "details": resp.json()})
    else:
        return jsonify({"error": f"Assignment failed: {resp.status_code} - {resp.text}"}), resp.status_code


@app.route("/api/copilot/remove", methods=["POST"])
@login_required
def api_copilot_remove():
    enterprise = session["enterprise"]
    data = request.get_json()
    usernames = data.get("usernames", [])

    if not usernames:
        return jsonify({"error": "No usernames provided."}), 400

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
        return jsonify({"error": f"Removal failed: {resp.status_code} - {resp.text}"}), resp.status_code


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5000)
