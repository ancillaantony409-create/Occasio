"""
Checks the approval, decline, suspend and notification paths.

Run from the project folder while the backend is running:
    python backend/tests/smoke_test.py

It uses the admin account from seed_admin.py and creates two test accounts
with unique emails each time, so it can be run again safely.
"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"
ADMIN_EMAIL = "admin@occasio.com"
ADMIN_PASSWORD = "admin123"
results = []


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            payload = json.loads(err.read() or b"{}")
        except ValueError:
            payload = {}
        return err.code, payload


def check(name, passed, detail=""):
    results.append(passed)
    line = ("PASS " if passed else "FAIL ") + name
    if not passed and detail:
        line += f"   [{detail}]"
    print(line)


def login(email, password):
    return call("POST", "/api/auth/login", {"email": email, "password": password})


def summary():
    passed = sum(results)
    print(f"\n{passed} of {len(results)} checks passed")
    if passed != len(results):
        print("Some checks failed. Copy this output and send it to your developer.")


def main():
    stamp = int(time.time())

    status, data = login(ADMIN_EMAIL, ADMIN_PASSWORD)
    check("Admin can log in", status == 200, str(data))
    admin = data.get("token")
    if not admin:
        return summary()

    # ---- Provider: register, wait, decline, reactivate, suspend ----
    org_email = f"test.org.{stamp}@example.com"
    status, data = call("POST", "/api/auth/register", {
        "full_name": "Test Catering", "email": org_email, "password": "secret123", "role": "organization"})
    check("Organization registration is accepted", status == 201, str(data))

    status, data = login(org_email, "secret123")
    check("Pending organization cannot log in", status == 403 and "pending" in data.get("error", "").lower(), str(data))

    status, pending = call("GET", "/api/admin/pending", token=admin)
    org = next((a for a in pending if a["email"] == org_email), None)
    check("New organization appears in Approvals", org is not None)
    if not org:
        return summary()

    status, data = call("PUT", f"/api/admin/users/{org['user_id']}/review",
                        {"decision": "decline", "reason": ""}, token=admin)
    check("Decline without a reason is refused", status == 400, str(data))

    status, data = call("PUT", f"/api/admin/users/{org['user_id']}/review",
                        {"decision": "decline", "reason": "Test decline"}, token=admin)
    check("Admin can decline with a reason", status == 200, str(data))

    status, data = login(org_email, "secret123")
    check("Declined account cannot log in", status == 403 and "rejected" in data.get("error", "").lower(), str(data))

    status, data = call("PUT", f"/api/admin/users/{org['user_id']}/status",
                        {"status": "active"}, token=admin)
    check("Admin can reactivate a declined account", status == 200, str(data))

    status, data = login(org_email, "secret123")
    check("Reactivated account can log in", status == 200 and "token" in data, str(data))
    org_token = data.get("token")

    if org_token:
        status, notes = call("GET", "/api/notifications", token=org_token)
        check("Organization got a notification about the decision",
              status == 200 and any("Test decline" in n["message"] for n in notes), str(notes)[:200])

    status, data = call("PUT", f"/api/admin/users/{org['user_id']}/status",
                        {"status": "suspended"}, token=admin)
    check("Admin can suspend an account", status == 200, str(data))

    status, data = login(org_email, "secret123")
    check("Suspended account cannot log in", status == 403, str(data))

    status, data = call("PUT", f"/api/admin/users/{org['user_id']}/status",
                        {"status": "active"}, token=admin)
    status, data = login(org_email, "secret123")
    check("Reactivated account can log in again", status == 200, str(data))

    # ---- Customer: no approval needed ----
    cust_email = f"test.customer.{stamp}@example.com"
    status, data = call("POST", "/api/auth/register", {
        "full_name": "Test Customer", "email": cust_email, "password": "secret123", "role": "customer"})
    check("Customer registration works without approval", status == 201, str(data))

    status, data = login(cust_email, "secret123")
    check("New customer can log in straight away", status == 200, str(data))

    # ---- Password reset: the request never reveals whether an account exists ----
    status, data = call("POST", "/api/auth/forgot-password", {"email": "nobody.here@example.com"})
    check("Reset request for an unknown email gives the same reply", status == 200, str(data))

    status, data = call("POST", "/api/auth/reset-password", {"token": "not-a-real-token", "new_password": "newsecret1"})
    check("A fake reset link is refused", status == 400, str(data))

    summary()


if __name__ == "__main__":
    main()
