import os
import re
import bcrypt
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity, get_jwt
from dotenv import load_dotenv
from db import get_connection

load_dotenv()

app = Flask(__name__)
CORS(app)
app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY", "change-this-secret-key")
jwt = JWTManager(app)

ALLOWED_ROLES = ["customer", "organization", "venue_owner"]

@app.route("/")
def home():
    return jsonify({"message": "Occasio backend is running"})

@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    phone = (data.get("phone") or "").strip()
    role = data.get("role") or ""

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email and password are required"}), 400
    if not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"error": "Invalid email address"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400
    if role not in ALLOWED_ROLES:
        return jsonify({"error": "Invalid role"}), 400

    # Customers are active immediately; providers wait for admin approval
    status = "active" if role == "customer" else "pending"
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email,))
            if cursor.fetchone():
                return jsonify({"error": "This email is already registered"}), 409

            cursor.execute(
                """INSERT INTO users (full_name, email, password_hash, phone, role, account_status)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (full_name, email, password_hash, phone, role, status)
            )
        conn.commit()
    finally:
        conn.close()

    message = "Registration successful" if status == "active" else "Registration received. Waiting for admin approval."
    return jsonify({"message": message}), 201

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, full_name, password_hash, role, account_status FROM users WHERE email = %s",
                (email,)
            )
            user = cursor.fetchone()
    finally:
        conn.close()

    if not user or not bcrypt.checkpw(password.encode("utf-8"), user["password_hash"].encode("utf-8")):
        return jsonify({"error": "Invalid email or password"}), 401

    if user["account_status"] != "active":
        return jsonify({"error": f"Account is {user['account_status']}"}), 403

    token = create_access_token(
        identity=str(user["user_id"]),
        additional_claims={"role": user["role"]}
    )
    return jsonify({
        "token": token,
        "user": {"user_id": user["user_id"], "full_name": user["full_name"], "role": user["role"]}
    }), 200

@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def me():
    user_id = get_jwt_identity()
    claims = get_jwt()
    return jsonify({"user_id": int(user_id), "role": claims.get("role")})

@app.route("/api/events", methods=["POST"])
@jwt_required()
def create_event():
    customer_id = int(get_jwt_identity())
    claims = get_jwt()
    if claims.get("role") != "customer":
        return jsonify({"error": "Only customers can create events"}), 403

    data = request.get_json() or {}
    event_type = data.get("event_type") or ""
    event_name = (data.get("event_name") or "").strip()
    event_date = data.get("event_date") or ""
    location = (data.get("location") or "").strip()
    guest_count = data.get("guest_count") or 0
    budget = data.get("budget") or 0
    requirements = (data.get("requirements") or "").strip()

    if not event_type or not event_name or not event_date:
        return jsonify({"error": "Event type, name and date are required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO events (customer_id, event_type, event_name, event_date,
                   location, guest_count, budget, requirements)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (customer_id, event_type, event_name, event_date,
                 location, guest_count, budget, requirements)
            )
            event_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Event created", "event_id": event_id}), 201

@app.route("/api/events", methods=["GET"])
@jwt_required()
def list_my_events():
    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM events WHERE customer_id = %s ORDER BY event_date",
                (customer_id,)
            )
            events = cursor.fetchall()
    finally:
        conn.close()

    for event in events:
        event["event_date"] = str(event["event_date"])
        event["created_at"] = str(event["created_at"])
        event["budget"] = float(event["budget"])

    return jsonify(events), 200

if __name__ == "__main__":
    app.run(debug=True, port=5000)