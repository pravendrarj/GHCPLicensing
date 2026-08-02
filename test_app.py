"""Quick integration test for the Flask app CSP and API endpoints."""
import requests

BASE = "http://127.0.0.1:5000"

def test_login_page_loads():
    r = requests.get(f"{BASE}/")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}"
    assert "Content-Security-Policy" in r.headers
    csp = r.headers["Content-Security-Policy"]
    print(f"[PASS] Login page loads (200)")
    print(f"  CSP: {csp}")

def test_members_page_redirects_without_auth():
    r = requests.get(f"{BASE}/members", allow_redirects=False)
    assert r.status_code == 302, f"Expected 302 redirect, got {r.status_code}"
    print(f"[PASS] /members redirects to login without auth (302)")

def test_csp_allows_inline_scripts():
    r = requests.get(f"{BASE}/")
    csp = r.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" in csp, f"CSP missing 'unsafe-inline': {csp}"
    print(f"[PASS] CSP allows inline scripts: {csp}")

def test_api_requires_auth():
    r = requests.get(f"{BASE}/api/members", allow_redirects=False)
    # Should redirect to login or return 401/403 since we have no session
    assert r.status_code in (302, 401, 403), f"Expected auth redirect, got {r.status_code}"
    print(f"[PASS] /api/members requires authentication (status={r.status_code})")

if __name__ == "__main__":
    test_login_page_loads()
    test_csp_allows_inline_scripts()
    test_members_page_redirects_without_auth()
    test_api_requires_auth()
    print("\n✓ All tests passed!")
