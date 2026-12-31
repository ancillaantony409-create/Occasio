import hashlib
import os
import secrets
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage
import bcrypt
from flask import Blueprint, jsonify, request
from db import get_connection

pr_bp = Blueprint("password_reset", __name__)

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:5500")
TOKEN_MINUTES = 30


def _hash(token):
    # Only a hash of the token is stored, so a leaked table can't be used to reset passwords
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def send_reset_email(to_address, name, link):
    body = (f"Hello {name},\n\n"
            f"Use this link to reset your Occasio password. It works for {TOKEN_MINUTES} minutes:\n{link}\n\n"
            "If you didn't ask for this, you can ignore this email.")

    host = os.getenv("MAIL_HOST")
    if not host:
        # No email settings yet: show the link in the backend window so the flow can still be tested
        print(f"[password reset] Email not configured. Reset link for {to_address}: {link}")
        return

    msg = EmailMessage()
    msg["Subject"] = "Reset your Occasio password"
    msg["From"] = os.getenv("MAIL_FROM", os.getenv("MAIL_USER"))
    msg["To"] = to_address
    msg.set_content(body)
    with smtplib.SMTP(host, int(os.getenv("MAIL_PORT", "587"))) as server:
        server.starttls()
        server.login(os.getenv("MAIL_USER"), os.getenv("MAIL_PASS"))
        server.send_message(msg)


@pr_bp.route("/api/auth/forgot-password", methods=["POST"])
def forgot_password():
    email = ((request.get_json() or {}).get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Please enter your email address"}), 400

    user = None
    token = None
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id, full_name, email FROM users WHERE email = %s", (email,))
            user = cursor.fetchone()
            if user:
                token = secrets.token_urlsafe(32)
                cursor.execute(
                    "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
                    (user["user_id"], _hash(token), datetime.now() + timedelta(minutes=TOKEN_MINUTES))
                )
        conn.commit()
    finally:
        conn.close()

    if user:
        link = f"{FRONTEND_URL}/reset-password.html?token={token}"
        try:
            send_reset_email(user["email"], user["full_name"], link)
        except Exception as err:
            print("[password reset] Could not send email:", err)

    # Same reply whether or not the email exists, so nobody can check who has an account
    return jsonify({"message": "If an account exists for this email, a reset link has been sent."}), 200


@pr_bp.route("/api/auth/reset-password", methods=["POST"])
def reset_password():
    data = request.get_json() or {}
    token = (data.get("token") or "").strip()
    new_password = data.get("new_password") or ""

    if not token:
        return jsonify({"error": "This reset link is incomplete. Request a new one."}), 400
    if len(new_password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT reset_id, user_id, expires_at FROM password_resets WHERE token_hash = %s AND used = 0",
                (_hash(token),)
            )
            row = cursor.fetchone()
            if not row or row["expires_at"] < datetime.now():
                return jsonify({"error": "This reset link has expired or was already used. Request a new one."}), 400

            password_hash = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            cursor.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", (password_hash, row["user_id"]))
            # Retire every reset link for this account, not just this one
            cursor.execute("UPDATE password_resets SET used = 1 WHERE user_id = %s", (row["user_id"],))
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Password updated. You can now sign in with your new password."}), 200
