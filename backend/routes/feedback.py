from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection

feedback_bp = Blueprint("feedback", __name__)

def require_role(role):
    if get_jwt().get("role") != role:
        return jsonify({"error": f"Only {role}s can use this"}), 403
    return None

def create_notification(cursor, user_id, message):
    """Other routes can call this to notify a user. Pass the open cursor."""
    cursor.execute(
        "INSERT INTO notifications (user_id, message) VALUES (%s, %s)",
        (user_id, message)
    )

# ---------- Notifications ----------

@feedback_bp.route("/api/notifications", methods=["GET"])
@jwt_required()
def list_notifications():
    user_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC",
                (user_id,)
            )
            items = cursor.fetchall()
    finally:
        conn.close()

    for item in items:
        item["is_read"] = bool(item["is_read"])
        item["created_at"] = str(item["created_at"])
    return jsonify(items), 200

@feedback_bp.route("/api/notifications/<int:notification_id>/read", methods=["PUT"])
@jwt_required()
def mark_notification_read(notification_id):
    user_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE notifications SET is_read = 1 WHERE notification_id = %s AND user_id = %s",
                (notification_id, user_id)
            )
            updated = cursor.rowcount
        conn.commit()
    finally:
        conn.close()

    if updated == 0:
        return jsonify({"error": "Notification not found"}), 404
    return jsonify({"message": "Marked as read"}), 200

# ---------- Complaints ----------

@feedback_bp.route("/api/complaints", methods=["POST"])
@jwt_required()
def submit_complaint():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    subject = (data.get("subject") or "").strip()
    description = (data.get("description") or "").strip()
    if not subject:
        return jsonify({"error": "Subject is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO complaints (user_id, subject, description) VALUES (%s, %s, %s)",
                (user_id, subject, description)
            )
            complaint_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Complaint submitted", "complaint_id": complaint_id}), 201

@feedback_bp.route("/api/complaints/mine", methods=["GET"])
@jwt_required()
def list_my_complaints():
    user_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM complaints WHERE user_id = %s ORDER BY created_at DESC",
                (user_id,)
            )
            items = cursor.fetchall()
    finally:
        conn.close()

    for item in items:
        item["created_at"] = str(item["created_at"])
    return jsonify(items), 200

@feedback_bp.route("/api/admin/complaints", methods=["GET"])
@jwt_required()
def admin_list_complaints():
    denied = require_role("admin")
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT c.*, u.full_name, u.email FROM complaints c
                   JOIN users u ON c.user_id = u.user_id ORDER BY c.created_at DESC"""
            )
            items = cursor.fetchall()
    finally:
        conn.close()

    for item in items:
        item["created_at"] = str(item["created_at"])
    return jsonify(items), 200

@feedback_bp.route("/api/admin/complaints/<int:complaint_id>", methods=["PUT"])
@jwt_required()
def admin_update_complaint(complaint_id):
    denied = require_role("admin")
    if denied:
        return denied

    data = request.get_json() or {}
    status = data.get("status") or ""
    admin_note = (data.get("admin_note") or "").strip()
    if status not in ["open", "in_review", "resolved"]:
        return jsonify({"error": "Status must be open, in_review or resolved"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE complaints SET status = %s, admin_note = %s WHERE complaint_id = %s",
                (status, admin_note, complaint_id)
            )
            updated = cursor.rowcount
        conn.commit()
    finally:
        conn.close()

    if updated == 0:
        return jsonify({"error": "Complaint not found"}), 404
    return jsonify({"message": f"Complaint {status}"}), 200

# ---------- Reviews ----------

@feedback_bp.route("/api/reviews", methods=["POST"])
@jwt_required()
def add_review():
    denied = require_role("customer")
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}
    organization_id = data.get("organization_id")
    rating = data.get("rating")
    comment = (data.get("comment") or "").strip()

    if not organization_id or rating is None:
        return jsonify({"error": "Organization and rating are required"}), 400
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        return jsonify({"error": "Rating must be a number"}), 400
    if rating < 1 or rating > 5:
        return jsonify({"error": "Rating must be between 1 and 5"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # Only customers with an accepted booking with this organization can review it
            cursor.execute(
                """SELECT b.request_id FROM booking_requests b
                   JOIN events e ON b.event_id = e.event_id
                   WHERE e.customer_id = %s AND b.organization_id = %s AND b.status = 'accepted'""",
                (customer_id, organization_id)
            )
            if not cursor.fetchone():
                return jsonify({"error": "You can only review an organization after an accepted booking"}), 403

            cursor.execute(
                """INSERT INTO reviews (customer_id, organization_id, rating, comment)
                   VALUES (%s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE rating = VALUES(rating), comment = VALUES(comment)""",
                (customer_id, organization_id, rating, comment)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Review saved"}), 201

@feedback_bp.route("/api/organizations/<int:organization_id>/reviews", methods=["GET"])
@jwt_required()
def list_organization_reviews(organization_id):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.rating, r.comment, r.created_at, u.full_name AS customer_name
                   FROM reviews r JOIN users u ON r.customer_id = u.user_id
                   WHERE r.organization_id = %s ORDER BY r.created_at DESC""",
                (organization_id,)
            )
            reviews = cursor.fetchall()
            cursor.execute(
                "SELECT ROUND(AVG(rating), 1) AS average, COUNT(*) AS total FROM reviews WHERE organization_id = %s",
                (organization_id,)
            )
            summary = cursor.fetchone()
    finally:
        conn.close()

    for review in reviews:
        review["created_at"] = str(review["created_at"])
    return jsonify({
        "average_rating": float(summary["average"]) if summary["average"] is not None else None,
        "total_reviews": summary["total"],
        "reviews": reviews
    }), 200

# ---------- Admin overview ----------

@feedback_bp.route("/api/admin/overview", methods=["GET"])
@jwt_required()
def admin_overview():
    denied = require_role("admin")
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT role, COUNT(*) AS total FROM users GROUP BY role")
            users_by_role = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) AS total FROM users WHERE account_status = 'pending'")
            pending = cursor.fetchone()["total"]
            cursor.execute("SELECT status, COUNT(*) AS total FROM booking_requests GROUP BY status")
            bookings_by_status = cursor.fetchall()
            cursor.execute("SELECT status, COUNT(*) AS total FROM venue_bookings GROUP BY status")
            reservations_by_status = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) AS total FROM complaints WHERE status = 'open'")
            open_complaints = cursor.fetchone()["total"]
            cursor.execute("SELECT COUNT(*) AS total FROM events")
            total_events = cursor.fetchone()["total"]
    finally:
        conn.close()

    return jsonify({
        "users_by_role": users_by_role,
        "pending_approvals": pending,
        "bookings_by_status": bookings_by_status,
        "reservations_by_status": reservations_by_status,
        "open_complaints": open_complaints,
        "total_events": total_events
    }), 200