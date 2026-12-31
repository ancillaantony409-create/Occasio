from datetime import date
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from db import get_connection
from routes.notify import notify_user

org_plan_bp = Blueprint("org_planning", __name__)


def _profile(cursor, user_id):
    cursor.execute(
        "SELECT organization_id, business_name FROM organization_profiles WHERE user_id = %s",
        (user_id,)
    )
    return cursor.fetchone()


# ---------- Availability (organization sets its dates) ----------
@org_plan_bp.route("/api/organization/availability", methods=["GET"])
@jwt_required()
def my_availability():
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can manage availability"}), 403
    user_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            profile = _profile(cursor, user_id)
            if not profile:
                return jsonify({"error": "Create your business profile first"}), 400
            cursor.execute(
                """SELECT available_date, is_available FROM organization_availability
                   WHERE organization_id = %s AND available_date >= CURDATE()
                   ORDER BY available_date""",
                (profile["organization_id"],)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["available_date"] = str(row["available_date"])
        row["is_available"] = bool(row["is_available"])
    return jsonify(rows), 200


@org_plan_bp.route("/api/organization/availability", methods=["PUT"])
@jwt_required()
def set_availability():
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can manage availability"}), 403
    user_id = int(get_jwt_identity())

    data = request.get_json() or {}
    try:
        chosen = date.fromisoformat(data.get("date") or "")
    except ValueError:
        return jsonify({"error": "Please choose a valid date"}), 400
    if chosen < date.today():
        return jsonify({"error": "You can't change a date in the past"}), 400
    is_available = 1 if data.get("is_available", True) else 0

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            profile = _profile(cursor, user_id)
            if not profile:
                return jsonify({"error": "Create your business profile first"}), 400
            cursor.execute(
                """INSERT INTO organization_availability (organization_id, available_date, is_available)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE is_available = VALUES(is_available)""",
                (profile["organization_id"], chosen.isoformat(), is_available)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Availability saved"}), 200


# ---------- Event plans ----------
@org_plan_bp.route("/api/organization/plans", methods=["POST"])
@jwt_required()
def submit_plan():
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can submit plans"}), 403
    user_id = int(get_jwt_identity())

    data = request.get_json() or {}
    request_id = data.get("request_id")
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    if not request_id or not title:
        return jsonify({"error": "Choose a confirmed booking and enter a plan title"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            profile = _profile(cursor, user_id)
            if not profile:
                return jsonify({"error": "Create your business profile first"}), 400

            # Only for bookings that are confirmed and belong to this organization
            cursor.execute(
                """SELECT b.event_id, e.customer_id, e.event_name
                   FROM booking_requests b JOIN events e ON b.event_id = e.event_id
                   WHERE b.request_id = %s AND b.organization_id = %s AND b.status = 'confirmed'""",
                (request_id, profile["organization_id"])
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "You can submit plans only for confirmed bookings"}), 403

            cursor.execute(
                """INSERT INTO event_plans (event_id, organization_id, title, description)
                   VALUES (%s, %s, %s, %s)""",
                (booking["event_id"], profile["organization_id"], title, description)
            )
            plan_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    notify_user(booking["customer_id"],
                f"{profile['business_name']} submitted a plan for {booking['event_name']}: {title}")
    return jsonify({"message": "Plan submitted", "plan_id": plan_id}), 201


@org_plan_bp.route("/api/organization/plans", methods=["GET"])
@jwt_required()
def my_plans():
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can view their plans"}), 403
    user_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            profile = _profile(cursor, user_id)
            if not profile:
                return jsonify([]), 200
            cursor.execute(
                """SELECT p.plan_id, p.title, p.description, p.status, p.customer_feedback,
                          p.created_at, e.event_name, e.event_date
                   FROM event_plans p JOIN events e ON p.event_id = e.event_id
                   WHERE p.organization_id = %s ORDER BY p.created_at DESC""",
                (profile["organization_id"],)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["created_at"] = str(row["created_at"])
        row["event_date"] = str(row["event_date"])
    return jsonify(rows), 200


@org_plan_bp.route("/api/events/<int:event_id>/plans", methods=["GET"])
@jwt_required()
def event_plans(event_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can view these plans"}), 403
    customer_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT event_id FROM events WHERE event_id = %s AND customer_id = %s",
                           (event_id, customer_id))
            if not cursor.fetchone():
                return jsonify({"error": "Event not found"}), 404
            cursor.execute(
                """SELECT p.plan_id, p.title, p.description, p.status, p.customer_feedback,
                          p.created_at, o.business_name
                   FROM event_plans p JOIN organization_profiles o ON p.organization_id = o.organization_id
                   WHERE p.event_id = %s ORDER BY p.created_at DESC""",
                (event_id,)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["created_at"] = str(row["created_at"])
    return jsonify(rows), 200


@org_plan_bp.route("/api/plans/<int:plan_id>/respond", methods=["PUT"])
@jwt_required()
def respond_plan(plan_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can respond to plans"}), 403
    customer_id = int(get_jwt_identity())

    data = request.get_json() or {}
    decision = data.get("decision") or ""
    feedback = (data.get("feedback") or "").strip()
    if decision not in ("approve", "changes"):
        return jsonify({"error": "Decision must be approve or changes"}), 400
    if decision == "changes" and not feedback:
        return jsonify({"error": "Tell the organization what to change"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT p.plan_id, p.title, p.status, e.event_name, o.user_id AS org_user_id
                   FROM event_plans p
                   JOIN events e ON p.event_id = e.event_id
                   JOIN organization_profiles o ON p.organization_id = o.organization_id
                   WHERE p.plan_id = %s AND e.customer_id = %s""",
                (plan_id, customer_id)
            )
            plan = cursor.fetchone()
            if not plan:
                return jsonify({"error": "Plan not found"}), 404
            if plan["status"] != "submitted":
                return jsonify({"error": "This plan has already been answered"}), 400

            new_status = "approved" if decision == "approve" else "changes_requested"
            cursor.execute(
                "UPDATE event_plans SET status = %s, customer_feedback = %s WHERE plan_id = %s",
                (new_status, feedback if decision == "changes" else None, plan_id)
            )
        conn.commit()
    finally:
        conn.close()

    if decision == "approve":
        notify_user(plan["org_user_id"], f"The customer approved your plan \"{plan['title']}\" for {plan['event_name']}.")
        return jsonify({"message": "Plan approved"}), 200

    notify_user(plan["org_user_id"],
                f"The customer asked for changes to \"{plan['title']}\" for {plan['event_name']}: {feedback}")
    return jsonify({"message": "Changes requested"}), 200
