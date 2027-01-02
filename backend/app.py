import os
import re
import bcrypt
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity, get_jwt
from dotenv import load_dotenv
from db import get_connection
from routes.notify import notify_user, customer_id_for_request

load_dotenv()

app = Flask(__name__)
CORS(app)
app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY", "change-this-secret-key")
jwt = JWTManager(app)

ALLOWED_ROLES = ["customer"]

@app.route("/")
def home():
    return jsonify({"message": "Occasio backend is running"})

# ---------- Authentication ----------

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

# ---------- Customer events ----------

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

# ---------- Admin ----------

def require_admin():
    """Returns an error response if the caller is not an admin, otherwise None."""
    if get_jwt().get("role") != "admin":
        return jsonify({"error": "Admins only"}), 403
    return None

@app.route("/api/admin/pending", methods=["GET"])
@jwt_required()
def list_pending_accounts():
    denied = require_admin()
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT user_id, full_name, email, phone, role, account_status, created_at
                   FROM users WHERE account_status = 'pending' ORDER BY created_at"""
            )
            accounts = cursor.fetchall()
    finally:
        conn.close()

    for account in accounts:
        account["created_at"] = str(account["created_at"])
    return jsonify(accounts), 200

@app.route("/api/admin/users/<int:user_id>/status", methods=["PUT"])
@jwt_required()
def update_account_status(user_id):
    denied = require_admin()
    if denied:
        return denied

    data = request.get_json() or {}
    new_status = data.get("status") or ""
    if new_status not in ["active", "rejected", "suspended"]:
        return jsonify({"error": "Status must be active, rejected or suspended"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET account_status = %s WHERE user_id = %s AND role != 'admin'",
                (new_status, user_id)
            )
            updated = cursor.rowcount
        conn.commit()
    finally:
        conn.close()

    if updated == 0:
        return jsonify({"error": "User not found"}), 404
    notify_user(user_id, f"Your account has been set to {new_status}.")
    return jsonify({"message": f"Account set to {new_status}"}), 200

# ---------- Organization profile and packages ----------

@app.route("/api/organization/profile", methods=["GET", "PUT"])
@jwt_required()
def organization_profile():
    user_id = int(get_jwt_identity())
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can manage a profile"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if request.method == "GET":
                cursor.execute("SELECT * FROM organization_profiles WHERE user_id = %s", (user_id,))
                profile = cursor.fetchone()
                if not profile:
                    return jsonify({"error": "Profile not created yet"}), 404
                return jsonify(profile), 200

            data = request.get_json() or {}
            business_name = (data.get("business_name") or "").strip()
            if not business_name:
                return jsonify({"error": "Business name is required"}), 400

            cursor.execute(
                """INSERT INTO organization_profiles (user_id, business_name, description, location, phone, services)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE business_name = VALUES(business_name),
                   description = VALUES(description), location = VALUES(location),
                   phone = VALUES(phone), services = VALUES(services)""",
                (user_id, business_name, data.get("description", ""), data.get("location", ""),
                 data.get("phone", ""), data.get("services", ""))
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Profile saved"}), 200

@app.route("/api/organization/packages", methods=["POST"])
@jwt_required()
def create_package():
    user_id = int(get_jwt_identity())
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can add packages"}), 403

    data = request.get_json() or {}
    category = data.get("service_category") or ""
    package_name = (data.get("package_name") or "").strip()
    price = data.get("price")
    if category not in ["catering", "photography", "decoration"] or not package_name or price is None:
        return jsonify({"error": "Category, package name and price are required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT organization_id FROM organization_profiles WHERE user_id = %s", (user_id,))
            profile = cursor.fetchone()
            if not profile:
                return jsonify({"error": "Create your organization profile first"}), 400

            cursor.execute(
                """INSERT INTO service_packages (organization_id, service_category, package_name, description, price)
                   VALUES (%s, %s, %s, %s, %s)""",
                (profile["organization_id"], category, package_name, data.get("description", ""), price)
            )
            package_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Package created", "package_id": package_id}), 201

@app.route("/api/organization/packages", methods=["GET"])
@jwt_required()
def list_my_packages():
    user_id = int(get_jwt_identity())
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can view their packages"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT p.* FROM service_packages p
                   JOIN organization_profiles o ON p.organization_id = o.organization_id
                   WHERE o.user_id = %s ORDER BY p.created_at""",
                (user_id,)
            )
            packages = cursor.fetchall()
    finally:
        conn.close()

    for package in packages:
        package["price"] = float(package["price"])
        package["created_at"] = str(package["created_at"])
    return jsonify(packages), 200

# ---------- Customer service search ----------

@app.route("/api/services", methods=["GET"])
@jwt_required()
def search_services():
    category = request.args.get("category", "").strip()
    location = request.args.get("location", "").strip()
    max_budget = request.args.get("max_budget", "").strip()

    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can search services"}), 403

    query = """
        SELECT p.package_id, p.service_category, p.package_name, p.description, p.price,
               o.organization_id, o.business_name, o.location,
               o.description AS business_description, o.phone AS business_phone,
               o.services AS business_services
        FROM service_packages p
        JOIN organization_profiles o ON p.organization_id = o.organization_id
        JOIN users u ON o.user_id = u.user_id
        WHERE u.account_status = 'active' AND u.role = 'organization'
    """
    params = []

    if category:
        query += " AND p.service_category = %s"
        params.append(category)
    if location:
        query += " AND o.location LIKE %s"
        params.append(f"%{location}%")
    if max_budget:
        query += " AND p.price <= %s"
        params.append(max_budget)

    query += " ORDER BY p.price"

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(query, params)
            packages = cursor.fetchall()
    finally:
        conn.close()

    for package in packages:
        package["price"] = float(package["price"])
    return jsonify(packages), 200

# ---------- Booking requests ----------

@app.route("/api/bookings", methods=["POST"])
@jwt_required()
def create_booking():
    customer_id = int(get_jwt_identity())
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can send booking requests"}), 403

    data = request.get_json() or {}
    event_id = data.get("event_id")
    package_id = data.get("package_id")
    message = (data.get("message") or "").strip()
    if not event_id or not package_id:
        return jsonify({"error": "Event and package are required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # The event must belong to this customer
            cursor.execute("SELECT event_id FROM events WHERE event_id = %s AND customer_id = %s",
                           (event_id, customer_id))
            if not cursor.fetchone():
                return jsonify({"error": "Event not found"}), 404

            cursor.execute("SELECT package_id, organization_id FROM service_packages WHERE package_id = %s",
                           (package_id,))
            package = cursor.fetchone()
            if not package:
                return jsonify({"error": "Package not found"}), 404

            cursor.execute(
                """INSERT INTO booking_requests (event_id, package_id, organization_id, customer_message)
                   VALUES (%s, %s, %s, %s)""",
                (event_id, package_id, package["organization_id"], message)
            )
            request_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Booking request sent", "request_id": request_id}), 201

@app.route("/api/bookings", methods=["GET"])
@jwt_required()
def list_bookings():
    user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if role == "customer":
                cursor.execute(
                    """SELECT b.request_id, b.status, b.customer_message, b.organization_response,
                              b.created_at, e.event_name, p.package_name, o.business_name,o.organization_id
                       FROM booking_requests b
                       JOIN events e ON b.event_id = e.event_id
                       JOIN service_packages p ON b.package_id = p.package_id
                       JOIN organization_profiles o ON b.organization_id = o.organization_id
                       WHERE e.customer_id = %s ORDER BY b.created_at""",
                    (user_id,))
            elif role == "organization":
                cursor.execute(
                    """SELECT b.request_id, b.status, b.customer_message, b.organization_response,
                              b.created_at, e.event_name, e.event_date, e.guest_count, p.package_name
                       FROM booking_requests b
                       JOIN events e ON b.event_id = e.event_id
                       JOIN service_packages p ON b.package_id = p.package_id
                       JOIN organization_profiles o ON b.organization_id = o.organization_id
                       WHERE o.user_id = %s ORDER BY b.created_at""",
                    (user_id,))
            else:
                return jsonify({"error": "Not allowed"}), 403
            bookings = cursor.fetchall()
    finally:
        conn.close()

    for booking in bookings:
        booking["created_at"] = str(booking["created_at"])
        if "event_date" in booking:
            booking["event_date"] = str(booking["event_date"])
    return jsonify(bookings), 200

@app.route("/api/bookings/<int:request_id>/respond", methods=["PUT"])
@jwt_required()
def respond_to_booking(request_id):
    user_id = int(get_jwt_identity())
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can respond to bookings"}), 403

    data = request.get_json() or {}
    status = data.get("status") or ""
    response_text = (data.get("response") or "").strip()
    if status not in ["accepted", "rejected", "clarification_requested"]:
        return jsonify({"error": "Status must be accepted, rejected or clarification_requested"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # Check that this booking was sent to this organization
            cursor.execute(
                """SELECT b.request_id FROM booking_requests b
                   JOIN organization_profiles o ON b.organization_id = o.organization_id
                   WHERE b.request_id = %s AND o.user_id = %s""",
                (request_id, user_id)
            )
            if not cursor.fetchone():
                return jsonify({"error": "Booking not found"}), 404

            cursor.execute(
                "UPDATE booking_requests SET status = %s, organization_response = %s WHERE request_id = %s",
                (status, response_text, request_id)
            )
        conn.commit()
    finally:
        conn.close()
    notify_user(customer_id_for_request(request_id), f"Your booking request was {status}.") 
    return jsonify({"message": f"Booking {status}"}), 200
from routes.venues import venue_bp
app.register_blueprint(venue_bp)
from routes.reservations import reservation_bp
app.register_blueprint(reservation_bp)
from routes.planning import planning_bp
app.register_blueprint(planning_bp)
from routes.feedback import feedback_bp
app.register_blueprint(feedback_bp)
from routes.quotations import quotation_bp
app.register_blueprint(quotation_bp)
from routes.event_manage import event_manage_bp
app.register_blueprint(event_manage_bp)
from routes.uploads import upload_bp
app.register_blueprint(upload_bp)
from routes.documents import doc_bp
app.register_blueprint(doc_bp)
from routes.earnings import earn_bp
app.register_blueprint(earn_bp)
from routes.admin_users import admin_users_bp
app.register_blueprint(admin_users_bp)
from routes.activity import activity_bp
app.register_blueprint(activity_bp)
from routes.org_planning import org_plan_bp
app.register_blueprint(org_plan_bp)
from routes.recommend import rec_bp
app.register_blueprint(rec_bp)
from routes.org_manage import org_manage_bp, register_booking_guard
from routes.venue_suggest import venue_suggest_bp
app.register_blueprint(org_manage_bp)
app.register_blueprint(venue_suggest_bp)
register_booking_guard(app)
from routes.password_reset import pr_bp
from routes.profile import profile_bp
app.register_blueprint(pr_bp)
app.register_blueprint(profile_bp)
from routes.cancellations import cancel_bp
app.register_blueprint(cancel_bp)
if __name__ == "__main__":
    app.run(debug=True, port=5000)